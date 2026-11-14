"""Resource inventory and coordinator-approved dispatch endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.api.dependencies import get_current_user, require_roles
from app.models.user import User
from app.models.resource import DispatchRecommendation, ResourceAssignment
from app.schemas.resource import (
    AssignmentCloseRequest,
    AssignmentRead,
    DemoSeedResponse,
    DispatchApprovalRequest,
    DispatchRecommendationCreate,
    DispatchRecommendationRead,
    DispatchRejectRequest,
    ResourceCreate,
    ResourceRead,
    ResourceStatusUpdate,
    ResourceStatusEventRead,
)
from app.services.resource_service import (
    approve_dispatch,
    complete_assignment,
    create_dispatch_recommendation,
    create_resource,
    get_dispatch_recommendation,
    list_assignments,
    list_dispatch_recommendations,
    list_resources,
    reject_dispatch_recommendation,
    seed_demo_resources,
    update_resource_status,
    list_resource_status_events,
)

router = APIRouter(tags=["resource coordination"], dependencies=[Depends(get_current_user)])


def _recommendation_response(recommendation: DispatchRecommendation) -> dict:
    data = {
        key: getattr(recommendation, key)
        for key in DispatchRecommendationRead.model_fields
        if hasattr(recommendation, key)
    }
    data["escalation_required"] = bool(
        recommendation.resource_shortage and recommendation.life_threat_mentioned
    )
    return data


@router.post("/resources/seed-demo", response_model=DemoSeedResponse, dependencies=[Depends(require_roles("admin"))])
def seed_resources(db: Session = Depends(get_db)):
    """Idempotently create the synthetic demo inventory; existing statuses are preserved."""
    return seed_demo_resources(db)


@router.post("/resources", response_model=ResourceRead, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_roles("admin"))])
def add_resource(payload: ResourceCreate, db: Session = Depends(get_db)):
    try:
        return create_resource(db, payload)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/resources", response_model=list[ResourceRead])
def read_resources(
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
):
    try:
        return list_resources(db, status_filter=status_filter)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.patch("/resources/{resource_id}/status", response_model=ResourceRead)
def change_resource_status(
    resource_id: int,
    payload: ResourceStatusUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "coordinator")),
):
    try:
        return update_resource_status(db, resource_id, payload.status, changed_by=current_user.email, note=payload.note)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/resources/{resource_id}/history", response_model=list[ResourceStatusEventRead])
def read_resource_status_history(
    resource_id: int,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    try:
        return list_resource_status_events(db, resource_id, limit=limit)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/dispatch-recommendations", response_model=DispatchRecommendationRead, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_roles("admin", "coordinator"))])
def make_dispatch_recommendation(
    payload: DispatchRecommendationCreate,
    db: Session = Depends(get_db),
):
    try:
        return create_dispatch_recommendation(db, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/dispatch-recommendations", response_model=list[DispatchRecommendationRead])
def read_dispatch_recommendations(
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    try:
        recommendations = list_dispatch_recommendations(db, status_filter=status_filter, limit=limit)
        return [_recommendation_response(item) for item in recommendations]
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/dispatch-recommendations/{recommendation_id}", response_model=DispatchRecommendationRead)
def read_dispatch_recommendation(recommendation_id: int, db: Session = Depends(get_db)):
    recommendation = get_dispatch_recommendation(db, recommendation_id)
    if recommendation is None:
        raise HTTPException(status_code=404, detail="Dispatch recommendation not found")
    return _recommendation_response(recommendation)


@router.post("/dispatch-recommendations/{recommendation_id}/approve", response_model=list[AssignmentRead])
def approve_recommendation(
    recommendation_id: int,
    payload: DispatchApprovalRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "coordinator")),
):
    recommendation = get_dispatch_recommendation(db, recommendation_id)
    if recommendation is None:
        raise HTTPException(status_code=404, detail="Dispatch recommendation not found")
    try:
        return approve_dispatch(
            db,
            recommendation,
            resource_ids=payload.resource_ids,
            approved_by=current_user.email,
            coordinator_note=payload.coordinator_note,
            capacity_override_reason=payload.capacity_override_reason,
            confirm_dispatch=payload.confirm_dispatch,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/dispatch-recommendations/{recommendation_id}/reject", response_model=DispatchRecommendationRead)
def reject_recommendation(
    recommendation_id: int,
    payload: DispatchRejectRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "coordinator")),
):
    recommendation = get_dispatch_recommendation(db, recommendation_id)
    if recommendation is None:
        raise HTTPException(status_code=404, detail="Dispatch recommendation not found")
    try:
        recommendation = reject_dispatch_recommendation(
            db, recommendation, rejected_by=current_user.email, reason=payload.reason
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _recommendation_response(recommendation)


@router.get("/dispatch-assignments", response_model=list[AssignmentRead])
def read_assignments(
    status_filter: str | None = Query(default="open", alias="status"),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
):
    try:
        return list_assignments(db, status_filter=status_filter, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/dispatch-assignments/{assignment_id}/complete", response_model=AssignmentRead)
def complete_dispatch_assignment(
    assignment_id: int,
    payload: AssignmentCloseRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "coordinator")),
):
    assignment = db.get(ResourceAssignment, assignment_id)
    if assignment is None:
        raise HTTPException(status_code=404, detail="Dispatch assignment not found")
    try:
        return complete_assignment(db, assignment, closed_by=current_user.email)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
