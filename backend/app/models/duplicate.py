"""Duplicate review and canonical incident grouping models.

Original reports are never deleted. Confirmed duplicates are linked to a
shared incident group, while every suggestion and coordinator decision remains
stored for auditability.
"""
from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DuplicateReviewStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED_DUPLICATE = "confirmed_duplicate"
    REJECTED_BY_COORDINATOR = "rejected_by_coordinator"
    NOT_MATCHED_BY_AI = "not_matched_by_ai"


class DuplicateDecision(str, Enum):
    CONFIRM_DUPLICATE = "confirm_duplicate"
    KEEP_SEPARATE = "keep_separate"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class DuplicateReview(Base):
    __tablename__ = "duplicate_reviews"
    __table_args__ = (
        UniqueConstraint("report_a_id", "report_b_id", name="uq_duplicate_review_pair"),
        CheckConstraint("report_a_id < report_b_id", name="ck_duplicate_review_order"),
        Index("ix_duplicate_reviews_status", "status"),
        Index("ix_duplicate_reviews_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_a_id: Mapped[int] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    report_b_id: Mapped[int] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    rule_score: Mapped[float] = mapped_column(Float, nullable=False)
    rule_reasons: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    llm_is_match: Mapped[bool] = mapped_column(Boolean, nullable=False)
    llm_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    llm_reasoning: Mapped[str] = mapped_column(Text, nullable=False)
    llm_evidence: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    ai_model: Mapped[str] = mapped_column(String(120), nullable=False)
    ai_usage: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[DuplicateReviewStatus] = mapped_column(
        SAEnum(DuplicateReviewStatus, name="duplicate_review_status"),
        nullable=False,
        default=DuplicateReviewStatus.PENDING,
    )
    reviewed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    coordinator_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class IncidentGroup(Base):
    """Canonical real-world incident represented by one or more source reports."""
    __tablename__ = "incident_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class IncidentGroupReport(Base):
    """Association preserving all original reports under a canonical incident."""
    __tablename__ = "incident_group_reports"
    __table_args__ = (
        UniqueConstraint("report_id", name="uq_incident_group_report_report"),
        Index("ix_incident_group_reports_group_id", "incident_group_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_group_id: Mapped[int] = mapped_column(
        ForeignKey("incident_groups.id", ondelete="CASCADE"), nullable=False
    )
    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"), nullable=False)
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
