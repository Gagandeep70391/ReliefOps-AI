"""Resource inventory, dispatch recommendations, and audited assignments."""
from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum as SAEnum,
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


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ResourceType(str, Enum):
    BOAT = "boat"
    WATER_TANKER = "water_tanker"
    MEDICAL_TEAM = "medical_team"
    FOOD_VEHICLE = "food_vehicle"


class ResourceStatus(str, Enum):
    AVAILABLE = "available"
    ASSIGNED = "assigned"
    MAINTENANCE = "maintenance"
    UNAVAILABLE = "unavailable"


class DispatchRecommendationStatus(str, Enum):
    PENDING = "pending"
    RESOURCE_SHORTAGE = "resource_shortage"
    APPROVED = "approved"
    REJECTED = "rejected"


class AssignmentStatus(str, Enum):
    OPEN = "open"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class Resource(Base):
    __tablename__ = "resources"
    __table_args__ = (
        UniqueConstraint("code", name="uq_resources_code"),
        Index("ix_resources_type_status", "resource_type", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    resource_type: Mapped[ResourceType] = mapped_column(
        SAEnum(ResourceType, name="resource_type"), nullable=False
    )
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    capacity_unit: Mapped[str] = mapped_column(String(40), nullable=False)
    current_location: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[ResourceStatus] = mapped_column(
        SAEnum(ResourceStatus, name="resource_status"),
        nullable=False,
        default=ResourceStatus.AVAILABLE,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class DispatchRecommendation(Base):
    __tablename__ = "dispatch_recommendations"
    __table_args__ = (
        CheckConstraint(
            "(incident_group_id IS NOT NULL AND report_id IS NULL) OR "
            "(incident_group_id IS NULL AND report_id IS NOT NULL)",
            name="ck_dispatch_recommendation_one_incident_reference",
        ),
        Index("ix_dispatch_recommendations_status", "status"),
        Index("ix_dispatch_recommendations_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_group_id: Mapped[int | None] = mapped_column(
        ForeignKey("incident_groups.id", ondelete="RESTRICT"), nullable=True
    )
    report_id: Mapped[int | None] = mapped_column(
        ForeignKey("reports.id", ondelete="RESTRICT"), nullable=True
    )
    priority: Mapped[str] = mapped_column(String(2), nullable=False)
    life_threat_mentioned: Mapped[bool] = mapped_column(nullable=False, default=False)
    people_affected: Mapped[int | None] = mapped_column(Integer, nullable=True)
    needs: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    resource_matches: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    resource_shortage: Mapped[bool] = mapped_column(nullable=False, default=False)
    assumptions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    ai_recommendation: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_assumptions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    ai_risks: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    ai_draft_status: Mapped[str] = mapped_column(String(30), nullable=False, default="unavailable")
    ai_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ai_usage: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[DispatchRecommendationStatus] = mapped_column(
        SAEnum(DispatchRecommendationStatus, name="dispatch_recommendation_status"),
        nullable=False,
        default=DispatchRecommendationStatus.PENDING,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(Text, nullable=True)


class ResourceAssignment(Base):
    __tablename__ = "resource_assignments"
    __table_args__ = (
        CheckConstraint(
            "(incident_group_id IS NOT NULL AND report_id IS NULL) OR "
            "(incident_group_id IS NULL AND report_id IS NOT NULL)",
            name="ck_resource_assignment_one_incident_reference",
        ),
        Index("ix_resource_assignments_resource_status", "resource_id", "status"),
        Index("ix_resource_assignments_incident_group", "incident_group_id"),
        Index("ix_resource_assignments_report", "report_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    resource_id: Mapped[int] = mapped_column(ForeignKey("resources.id", ondelete="RESTRICT"), nullable=False)
    recommendation_id: Mapped[int] = mapped_column(
        ForeignKey("dispatch_recommendations.id", ondelete="RESTRICT"), nullable=False
    )
    incident_group_id: Mapped[int | None] = mapped_column(
        ForeignKey("incident_groups.id", ondelete="RESTRICT"), nullable=True
    )
    report_id: Mapped[int | None] = mapped_column(
        ForeignKey("reports.id", ondelete="RESTRICT"), nullable=True
    )
    status: Mapped[AssignmentStatus] = mapped_column(
        SAEnum(AssignmentStatus, name="assignment_status"),
        nullable=False,
        default=AssignmentStatus.OPEN,
    )
    assigned_by: Mapped[str] = mapped_column(String(120), nullable=False)
    coordinator_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by: Mapped[str | None] = mapped_column(String(120), nullable=True)


class ResourceStatusEvent(Base):
    """Append-only audit record for every operational resource status transition."""
    __tablename__ = "resource_status_events"
    __table_args__ = (
        Index("ix_resource_status_events_resource_time", "resource_id", "changed_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    resource_id: Mapped[int] = mapped_column(ForeignKey("resources.id", ondelete="RESTRICT"), nullable=False)
    previous_status: Mapped[str] = mapped_column(String(24), nullable=False)
    new_status: Mapped[str] = mapped_column(String(24), nullable=False)
    changed_by: Mapped[str] = mapped_column(String(120), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    change_source: Mapped[str] = mapped_column(String(40), nullable=False, default="manual_update")
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
