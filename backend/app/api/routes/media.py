"""Image/audio intake and Nexus media processing endpoints."""
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.api.dependencies import get_current_user, require_roles
from app.models.media import MediaAsset
from app.models.report import Report
from app.schemas.media import (
    AudioTranscriptionResponse, ImageAnalysisResponse, MediaUploadResponse, MediaAssetRead,
)
from app.services.media_service import (
    MediaProcessingError, analyze_image_with_nexus, get_media_asset,
    resolve_storage_key, save_media_report, transcribe_audio_with_nexus,
)
from app.services.report_service import get_report
from app.services.normalization_service import NormalizationError, normalize_report

router = APIRouter(tags=["multimodal intake"], dependencies=[Depends(get_current_user)])


@router.post("/reports/upload-image", response_model=MediaUploadResponse, status_code=201, dependencies=[Depends(require_roles("admin", "coordinator"))])
async def upload_image_report(
    file: UploadFile = File(...),
    source_description: str | None = Form(default=None),
    context_text: str | None = Form(default=None),
    db: Session = Depends(get_db),
):
    data = await file.read(settings.max_image_bytes + 1)
    if len(data) > settings.max_image_bytes:
        raise HTTPException(status_code=413, detail=f"Image exceeds {settings.max_image_bytes} byte limit")
    try:
        report, asset = save_media_report(
            db, media_type="image", filename=file.filename, declared_mime=file.content_type,
            data=data, source_description=source_description, context_text=context_text,
        )
        return {"report": report, "media_asset": asset}
    except ValueError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc


@router.post("/reports/upload-audio", response_model=MediaUploadResponse, status_code=201, dependencies=[Depends(require_roles("admin", "coordinator"))])
async def upload_audio_report(
    file: UploadFile = File(...),
    source_description: str | None = Form(default=None),
    context_text: str | None = Form(default=None),
    db: Session = Depends(get_db),
):
    data = await file.read(settings.max_audio_bytes + 1)
    if len(data) > settings.max_audio_bytes:
        raise HTTPException(status_code=413, detail=f"Audio exceeds {settings.max_audio_bytes} byte limit")
    try:
        report, asset = save_media_report(
            db, media_type="audio", filename=file.filename, declared_mime=file.content_type,
            data=data, source_description=source_description, context_text=context_text,
        )
        return {"report": report, "media_asset": asset}
    except ValueError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc


@router.post("/reports/{report_id}/analyze-image", response_model=ImageAnalysisResponse, dependencies=[Depends(require_roles("admin", "coordinator"))])
def analyze_uploaded_image(report_id: int, db: Session = Depends(get_db)):
    report = get_report(db, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    if str(getattr(report.source_type, "value", report.source_type)) != "image":
        raise HTTPException(status_code=422, detail="Report is not an image report")
    asset = get_media_asset(db, report_id, "image")
    if asset is None:
        raise HTTPException(status_code=404, detail="Image media asset not found")
    try:
        result = analyze_image_with_nexus(db, report, asset)
        return {
            "report_id": report_id,
            "media_asset_id": asset.id,
            "processing_status": asset.processing_status,
            "analysis": result["analysis"],
            "priority_assessment": result["priority_assessment"],
            "normalized_data": result["normalized_data"],
            "ai_model": asset.ai_model,
            "ai_usage": result["ai_usage"],
        }
    except MediaProcessingError as exc:
        message = str(exc)
        code = 503 if "not configured" in message else 502
        raise HTTPException(status_code=code, detail=message) from exc


@router.post("/reports/{report_id}/transcribe-audio", response_model=AudioTranscriptionResponse, dependencies=[Depends(require_roles("admin", "coordinator"))])
def transcribe_uploaded_audio(report_id: int, db: Session = Depends(get_db)):
    report = get_report(db, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    if str(getattr(report.source_type, "value", report.source_type)) != "audio":
        raise HTTPException(status_code=422, detail="Report is not an audio report")
    asset = get_media_asset(db, report_id, "audio")
    if asset is None:
        raise HTTPException(status_code=404, detail="Audio media asset not found")
    try:
        result = transcribe_audio_with_nexus(db, report, asset)
        normalization_error = None
        try:
            normalize_report(db, report)
        except NormalizationError as exc:
            # Keep the successful transcript available for review/retry. The
            # report is marked failed by normalize_report and remains retryable
            # through the existing normalize endpoint.
            normalization_error = str(exc)
        return {
            "report_id": report_id,
            "media_asset_id": asset.id,
            "processing_status": asset.processing_status,
            "transcript": result["transcript"],
            "report_status": report.status.value if hasattr(report.status, "value") else str(report.status),
            "normalized_data": report.normalized_data,
            "normalization_error": normalization_error,
            "ai_model": asset.ai_model,
            "ai_usage": result["ai_usage"],
        }
    except MediaProcessingError as exc:
        message = str(exc)
        code = 503 if "not configured" in message else 502
        raise HTTPException(status_code=code, detail=message) from exc


@router.get("/reports/{report_id}/media", response_model=list[MediaAssetRead])
def list_report_media(report_id: int, db: Session = Depends(get_db)):
    report = get_report(db, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    from sqlalchemy import select
    from app.models.media import MediaAsset
    return list(db.scalars(select(MediaAsset).where(MediaAsset.report_id == report_id).order_by(MediaAsset.created_at)).all())


@router.get("/media-assets/{asset_id}/content")
def download_media_content(asset_id: int, db: Session = Depends(get_db)):
    from app.models.media import MediaAsset
    asset = db.get(MediaAsset, asset_id)
    if asset is None:
        raise HTTPException(status_code=404, detail="Media asset not found")
    try:
        path = resolve_storage_key(asset.storage_key)
    except MediaProcessingError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Stored media file is missing")
    return FileResponse(path, media_type=asset.mime_type, filename=asset.original_filename)
