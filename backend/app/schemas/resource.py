"""API schemas for resource inventory and dispatch coordination."""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.resource import (
    AssignmentStatus,
    DispatchRecommendationStatus,
    ResourceStatus,
    ResourceType,
)


class IncidentReference(BaseModel):
    incident_group_id: int | None = Field(default=None, ge=1)
    report_id: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def exactly_one_reference(self):
        if (self.incident_group_id is None) == (self.report_id is None):
            raise ValueError("Provide exactly one of incident_group_id or report_id")
        return self


class ResourceCreate(BaseModel):
    code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    display_name: str = Field(min_length=2, max_length=120)
    resource_type: ResourceType
    capacity: int = Field(gt=0, le=1_000_000)
    capacity_unit: str = Field(min_length=1, max_length=40)
    current_location: str | None = Field(default=None, max_length=255)


class ResourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    display_name: str
    resource_type: ResourceType
    capacity: int
    capacity_unit: str
    current_location: str | None
    status: ResourceStatus
    updated_at: datetime


class ResourceStatusUpdate(BaseModel):
    status: ResourceStatus
    # Caller-supplied attribution is audit metadata, not authenticated identity.
    changed_by: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def cannot_manually_set_assigned(self):
        if self.status == ResourceStatus.ASSIGNED:
            raise ValueError("Resources become assigned only through approved dispatch")
        return self


class ResourceStatusEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    resource_id: int
    previous_status: str
    new_status: str
    changed_by: str
    note: str | None
    change_source: str
    changed_at: datetime


class DemoSeedResponse(BaseModel):
    created: int
    already_present: int
    resources: list[ResourceRead]


class DispatchRecommendationCreate(IncidentReference):
    pass


class FitStatus(str, Enum):
    SUITABLE = "suitable"
    CAPACITY_UNKNOWN = "capacity_unknown"
    INSUFFICIENT_CAPACITY = "insufficient_capacity"


class ResourceCandidate(BaseModel):
    resource_id: int
    code: str
    display_name: str
    resource_type: ResourceType
    capacity: int
    capacity_unit: str
    fit_status: FitStatus
    reason: str


class NeedResourceMatch(BaseModel):
    need: str
    resource_type: ResourceType
    match_status: str
    required_capacity: int | None = None
    required_capacity_unit: str | None = None
    candidate_resources: list[ResourceCandidate] = Field(default_factory=list)
    suggested_resource_ids: list[int] = Field(default_factory=list)
    coordinator_check_required: bool = False


class DispatchRecommendationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    incident_group_id: int | None
    report_id: int | None
    priority: str
    life_threat_mentioned: bool
    people_affected: int | None
    needs: list[str]
    resource_matches: list[NeedResourceMatch]
    resource_shortage: bool
    escalation_required: bool
    assumptions: list[str]
    ai_recommendation: str | None
    ai_assumptions: list[str]
    ai_risks: list[str]
    ai_draft_status: str
    ai_model: str | None
    ai_usage: dict
    status: DispatchRecommendationStatus
    created_at: datetime
    decided_at: datetime | None
    decided_by: str | None
    decision_note: str | None


class DispatchApprovalRequest(BaseModel):
    resource_ids: list[int] = Field(min_length=1, max_length=20)
    approved_by: str | None = Field(default=None, max_length=120)
    coordinator_note: str | None = Field(default=None, max_length=2000)
    capacity_override_reason: str | None = Field(default=None, max_length=1000)
    confirm_dispatch: bool = False

    @model_validator(mode="after")
    def unique_resource_ids(self):
        if len(set(self.resource_ids)) != len(self.resource_ids):
            raise ValueError("resource_ids must not contain duplicates")
        return self


class DispatchRejectRequest(BaseModel):
    rejected_by: str | None = Field(default=None, max_length=120)
    reason: str = Field(min_length=3, max_length=2000)


class AssignmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    resource_id: int
    recommendation_id: int
    incident_group_id: int | None
    report_id: int | None
    status: AssignmentStatus
    assigned_by: str
    coordinator_note: str | None
    assigned_at: datetime
    closed_at: datetime | None
    closed_by: str | None


class AssignmentCloseRequest(BaseModel):
    closed_by: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=1000)
