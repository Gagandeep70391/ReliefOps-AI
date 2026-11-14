"""Duplicate review queue and canonical incident group endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.api.dependencies import get_current_user, require_roles
from app.models.user import User
from app.models.duplicate import DuplicateDecision, DuplicateReview
from app.schemas.duplicate import (
    DuplicateCheckResponse,
    DuplicateDecisionRequest,
    DuplicateReviewRead,
    IncidentGroupRead,
)
from app.services.duplicate_service import (
    DuplicateDetectionError,
    decide_duplicate_review,
    find_duplicate_candidates,
    list_duplicate_reviews,
    list_incident_groups,
)
from app.services.report_service import get_report

router = APIRouter(tags=["duplicate management"], dependencies=[Depends(get_current_user)])


@router.post("/reports/{report_id}/find-duplicates", response_model=DuplicateCheckResponse, dependencies=[Depends(require_roles("admin", "coordinator"))])
def run_duplicate_check(
    report_id: int,
    lookback_hours: int = Query(default=3, ge=1, le=72),
    candidate_limit: int = Query(default=10, ge=1, le=30),
    db: Session = Depends(get_db),
):
    report = get_report(db, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    try:
        return find_duplicate_candidates(
            db, report, lookback_hours=lookback_hours, candidate_limit=candidate_limit
        )
    except DuplicateDetectionError as exc:
        message = str(exc)
        if "Nexus API key is not configured" in message:
            raise HTTPException(status_code=503, detail=message) from exc
        if "requires extracted report text" in message:
            raise HTTPException(status_code=422, detail=message) from exc
        raise HTTPException(status_code=502, detail=f"Duplicate assessment failed: {message}") from exc


@router.get("/duplicate-reviews", response_model=list[DuplicateReviewRead])
def read_duplicate_reviews(
    status_filter: str | None = Query(default="pending", alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    try:
        return list_duplicate_reviews(db, status_filter=status_filter, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.patch("/duplicate-reviews/{review_id}", response_model=DuplicateReviewRead)
def review_duplicate_candidate(
    review_id: int,
    payload: DuplicateDecisionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "coordinator")),
):
    review = db.get(DuplicateReview, review_id)
    if review is None:
        raise HTTPException(status_code=404, detail="Duplicate review not found")
    try:
        return decide_duplicate_review(
            db,
            review,
            decision=DuplicateDecision(payload.decision.value),
            reviewed_by=current_user.email,
            coordinator_note=payload.coordinator_note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/incident-groups", response_model=list[IncidentGroupRead])
def read_incident_groups(
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return list_incident_groups(db, limit=limit)
