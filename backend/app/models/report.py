"""Database model for original incoming reports.

Reports remain immutable source records. Later processing links reports to a
canonical incident; duplicate reports are not deleted.
"""
from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import DateTime, Enum as SAEnum, Index, Integer, String, Text
from sqlalchemy.dialects.mysql import JSON
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ReportSourceType(str, Enum):
    TEXT = "text"
    IMAGE = "image"
    AUDIO = "audio"


class ReportStatus(str, Enum):
    RECEIVED = "received"
    PROCESSING = "processing"
    NEEDS_REVIEW = "needs_review"
    PROCESSED = "processed"
    FAILED = "failed"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (
        Index("ix_reports_received_at", "received_at"),
        Index("ix_reports_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_type: Mapped[ReportSourceType] = mapped_column(
        SAEnum(ReportSourceType, name="report_source_type"),
        nullable=False,
        default=ReportSourceType.TEXT,
    )
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_description: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[ReportStatus] = mapped_column(
        SAEnum(ReportStatus, name="report_status"),
        nullable=False,
        default=ReportStatus.RECEIVED,
    )
    # Reserved for later, validated extraction. Raw source content stays available.
    normalized_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
