"""Situation summaries, audio briefings, shift handovers and map feed."""
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.api.dependencies import get_current_user, require_roles
from app.models.user import User
from app.models.media import AudioBriefingArtifact, ShiftHandover, LocationVerification
from app.models.report import Report
from app.schemas.media import (
    AudioBriefingRead, ShiftHandoverCreate, ShiftHandoverRead,
    SituationSummaryCreate, SituationSummaryRead, LocationVerificationRequest, LocationVerificationRead,
)
from app.services.situation_service import (
    SituationServiceError, create_audio_briefing, create_shift_handover,
    create_situation_summary, get_audio_artifact, get_audio_path,
    get_handover_summary, get_summary, list_situation_summaries, list_shift_handovers,
)

router = APIRouter(tags=["situation reporting"], dependencies=[Depends(get_current_user)])


@router.patch("/reports/{report_id}/verify-location", response_model=LocationVerificationRead)
def verify_report_location(report_id: int, payload: LocationVerificationRequest, db: Session = Depends(get_db), current_user: User = Depends(require_roles("admin", "coordinator"))):
    report = db.get(Report, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    normalized = dict(report.normalized_data or {})
    location = dict(normalized.get("location", {})) if isinstance(normalized.get("location"), dict) else {}
    location.update({
        "latitude": payload.latitude,
        "longitude": payload.longitude,
        "ward": payload.ward or location.get("ward"),
        "description": payload.location_description or location.get("description"),
        "verified": True,
    })
    normalized["location"] = location
    report.normalized_data = normalized
    audit = LocationVerification(
        report_id=report.id,
        latitude=payload.latitude,
        longitude=payload.longitude,
        ward=payload.ward or location.get("ward"),
        location_description=payload.location_description or location.get("description"),
        verified_by=current_user.email,
        verification_note=payload.verification_note.strip() if payload.verification_note else None,
    )
    db.add(audit)
    db.commit()
    db.refresh(audit)
    return audit



@router.post("/situation-summaries", response_model=SituationSummaryRead, status_code=201)
def generate_situation_summary(payload: SituationSummaryCreate, db: Session = Depends(get_db), current_user: User = Depends(require_roles("admin", "coordinator"))):
    try:
        return create_situation_summary(
            db, created_by=current_user.email, focus=payload.focus, report_limit=payload.report_limit
        )
    except SituationServiceError as exc:
        message = str(exc)
        code = 503 if "not configured" in message else 502
        raise HTTPException(status_code=code, detail=message) from exc


@router.get("/situation-summaries", response_model=list[SituationSummaryRead])
def read_situation_summaries(
    limit: int = Query(default=50, ge=1, le=200), db: Session = Depends(get_db)
):
    return list_situation_summaries(db, limit=limit)


@router.get("/situation-summaries/{summary_id}", response_model=SituationSummaryRead)
def read_situation_summary(summary_id: int, db: Session = Depends(get_db)):
    summary = get_summary(db, summary_id)
    if summary is None:
        raise HTTPException(status_code=404, detail="Situation summary not found")
    return summary


@router.post("/situation-summaries/{summary_id}/audio", response_model=AudioBriefingRead, status_code=201)
def generate_audio_briefing(summary_id: int, db: Session = Depends(get_db), _current_user: User = Depends(require_roles("admin", "coordinator"))):
    summary = get_summary(db, summary_id)
    if summary is None:
        raise HTTPException(status_code=404, detail="Situation summary not found")
    try:
        artifact = create_audio_briefing(db, summary)
    except SituationServiceError as exc:
        message = str(exc)
        code = 503 if "not configured" in message else 502
        raise HTTPException(status_code=code, detail=message) from exc
    return {
        "id": artifact.id,
        "summary_id": artifact.summary_id,
        "mime_type": artifact.mime_type,
        "size_bytes": artifact.size_bytes,
        "ai_model": artifact.ai_model,
        "voice": artifact.voice,
        "usage_reported": artifact.usage_reported,
        "created_at": artifact.created_at,
        "download_url": f"/api/v1/situation-summaries/{summary_id}/audio",
    }


@router.get("/situation-summaries/{summary_id}/audio")
def download_audio_briefing(summary_id: int, db: Session = Depends(get_db)):
    artifact = get_audio_artifact(db, summary_id)
    if artifact is None:
        raise HTTPException(status_code=404, detail="No generated audio briefing exists for this summary")
    try:
        path = get_audio_path(artifact)
    except SituationServiceError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path, media_type=artifact.mime_type, filename=f"reliefops-situation-{summary_id}.wav")


@router.post("/shift-handovers", response_model=ShiftHandoverRead, status_code=201)
def create_handover(payload: ShiftHandoverCreate, db: Session = Depends(get_db), current_user: User = Depends(require_roles("admin", "coordinator"))):
    try:
        handover = create_shift_handover(
            db,
            outgoing_coordinator=current_user.email,
            incoming_coordinator=payload.incoming_coordinator,
            handover_notes=payload.handover_notes,
            report_limit=payload.report_limit,
        )
    except SituationServiceError as exc:
        message = str(exc)
        code = 503 if "not configured" in message else 502
        raise HTTPException(status_code=code, detail=message) from exc
    return {
        "id": handover.id,
        "summary_id": handover.summary_id,
        "outgoing_coordinator": handover.outgoing_coordinator,
        "incoming_coordinator": handover.incoming_coordinator,
        "handover_notes": handover.handover_notes,
        "created_at": handover.created_at,
        "situation_summary": get_handover_summary(db, handover),
    }


@router.get("/shift-handovers")
def read_shift_handovers(limit: int = Query(default=50, ge=1, le=200), db: Session = Depends(get_db)):
    rows = list_shift_handovers(db, limit=limit)
    return [
        {
            "id": item.id,
            "summary_id": item.summary_id,
            "outgoing_coordinator": item.outgoing_coordinator,
            "incoming_coordinator": item.incoming_coordinator,
            "handover_notes": item.handover_notes,
            "created_at": item.created_at,
            "situation_summary": get_handover_summary(db, item),
        }
        for item in rows
    ]


@router.get("/shift-handovers/{handover_id}", response_model=ShiftHandoverRead)
def read_handover(handover_id: int, db: Session = Depends(get_db)):
    handover = db.get(ShiftHandover, handover_id)
    if handover is None:
        raise HTTPException(status_code=404, detail="Shift handover not found")
    return {
        "id": handover.id,
        "summary_id": handover.summary_id,
        "outgoing_coordinator": handover.outgoing_coordinator,
        "incoming_coordinator": handover.incoming_coordinator,
        "handover_notes": handover.handover_notes,
        "created_at": handover.created_at,
        "situation_summary": get_handover_summary(db, handover),
    }


@router.get("/situation/map-data")
def situation_map_data(db: Session = Depends(get_db)):
    """Return only coordinates explicitly stored/verified; never geocode guesses."""
    reports = list(db.scalars(select(Report).order_by(Report.received_at.desc()).limit(200)).all())
    features = []
    unmapped = []
    for report in reports:
        data = report.normalized_data if isinstance(report.normalized_data, dict) else {}
        location = data.get("location", {}) if isinstance(data.get("location"), dict) else {}
        lat, lon = location.get("latitude"), location.get("longitude")
        item = {
            "report_id": report.id,
            "priority": (data.get("priority_assessment") or {}).get("priority", "unknown"),
            "ward": location.get("ward"),
            "location_verified": bool(location.get("verified", False)),
            "people_affected": data.get("people_affected"),
        }
        if isinstance(lat, (float, int)) and isinstance(lon, (float, int)) and item["location_verified"]:
            features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": item})
        else:
            unmapped.append(item)
    return {
        "type": "FeatureCollection",
        "features": features,
        "unmapped_reports": unmapped,
        "note": "Reports without explicitly coordinator-verified coordinates are not plotted; no location is inferred.",
    }
