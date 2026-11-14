"""Business operations for incoming reports."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.report import Report, ReportSourceType, ReportStatus
from app.schemas.report import ReportCreate


def create_report(db: Session, payload: ReportCreate) -> Report:
    report = Report(
        source_type=ReportSourceType(payload.source_type.value),
        raw_text=payload.raw_text.strip() if payload.raw_text else None,
        source_description=payload.source_description.strip() if payload.source_description else None,
        status=ReportStatus.RECEIVED,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def list_reports(db: Session, limit: int = 50, offset: int = 0) -> list[Report]:
    statement = select(Report).order_by(Report.received_at.desc(), Report.id.desc()).limit(limit).offset(offset)
    return list(db.scalars(statement).all())


def get_report(db: Session, report_id: int) -> Report | None:
    return db.get(Report, report_id)
