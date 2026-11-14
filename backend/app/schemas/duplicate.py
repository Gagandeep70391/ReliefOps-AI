"""API schemas for duplicate checks and coordinator decisions."""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DuplicateDecisionInput(str, Enum):
    CONFIRM_DUPLICATE = "confirm_duplicate"
    KEEP_SEPARATE = "keep_separate"


class DuplicateReviewStatusOutput(str, Enum):
    PENDING = "pending"
    CONFIRMED_DUPLICATE = "confirmed_duplicate"
    REJECTED_BY_COORDINATOR = "rejected_by_coordinator"
    NOT_MATCHED_BY_AI = "not_matched_by_ai"


class DuplicateDecisionRequest(BaseModel):
    decision: DuplicateDecisionInput
    reviewed_by: str | None = Field(default=None, max_length=120)
    coordinator_note: str | None = Field(default=None, max_length=2000)


class DuplicateReviewRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    report_a_id: int
    report_b_id: int
    rule_score: float
    rule_reasons: list[str]
    llm_is_match: bool
    llm_confidence: float
    llm_reasoning: str
    llm_evidence: list[str]
    ai_model: str
    ai_usage: dict
    status: DuplicateReviewStatusOutput
    reviewed_by: str | None
    coordinator_note: str | None
    reviewed_at: datetime | None
    created_at: datetime


class DuplicateCheckResponse(BaseModel):
    report_id: int
    reports_considered: int
    rule_candidates: int
    new_reviews_created: int
    already_assessed: int
    llm_rejected: int
    reviews: list[DuplicateReviewRead]


class IncidentGroupRead(BaseModel):
    id: int
    report_ids: list[int]
    created_at: datetime
