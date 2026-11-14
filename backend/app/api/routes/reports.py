"""Report intake and retrieval endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.api.dependencies import get_current_user, require_roles
from app.schemas.report import ReportCreate, ReportRead
from app.services.report_service import create_report, get_report, list_reports
from app.services.normalization_service import NormalizationError, normalize_report

router = APIRouter(prefix="/reports", tags=["reports"], dependencies=[Depends(get_current_user)])


@router.post("", response_model=ReportRead, status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_roles("admin", "coordinator"))])
def submit_report(payload: ReportCreate, db: Session = Depends(get_db)):
    """Store an original report. AI processing is deliberately a separate step."""
    return create_report(db, payload)


@router.get("", response_model=list[ReportRead])
def read_reports(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return list_reports(db, limit=limit, offset=offset)


@router.get("/{report_id}", response_model=ReportRead)
def read_report(report_id: int, db: Session = Depends(get_db)):
    report = get_report(db, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


@router.post("/{report_id}/normalize", response_model=ReportRead, dependencies=[Depends(require_roles("admin", "coordinator"))])
def normalize_existing_report(report_id: int, db: Session = Depends(get_db)):
    """Normalise a stored text report with Nexus and calculate priority in code."""
    report = get_report(db, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    try:
        return normalize_report(db, report)
    except NormalizationError as exc:
        message = str(exc)
        if "Nexus API key is not configured" in message:
            raise HTTPException(status_code=503, detail=message) from exc
        if "no extracted text" in message:
            raise HTTPException(status_code=422, detail=message) from exc
        raise HTTPException(status_code=502, detail=f"Incident normalisation failed: {message}") from exc
