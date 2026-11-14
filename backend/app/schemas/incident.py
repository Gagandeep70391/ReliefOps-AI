"""Validated incident extraction and deterministic priority schemas."""
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class NeedType(str, Enum):
    RESCUE = "rescue"
    WATER = "water"
    MEDICAL = "medical"
    FOOD = "food"


class IncidentType(str, Enum):
    RESCUE = "rescue"
    MEDICAL = "medical"
    WATER = "water"
    FOOD = "food"
    FLOODING = "flooding"
    UNKNOWN = "unknown"


class PriorityLevel(str, Enum):
    P0 = "P0"
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class ExtractedLocation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str | None = Field(default=None, max_length=500)
    ward: str | None = Field(default=None, max_length=100)
    # Coordinates are accepted only when explicitly present in source evidence.
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    verified: bool = False
    evidence: list[str] = Field(default_factory=list, max_length=10)


class IncidentExtraction(BaseModel):
    """AI-extracted facts. Unknown or unsupported values must remain null/empty."""
    model_config = ConfigDict(extra="forbid")

    incident_type: IncidentType = IncidentType.UNKNOWN
    location: ExtractedLocation = Field(default_factory=ExtractedLocation)
    people_affected: int | None = Field(default=None, ge=0, le=1_000_000)
    people_affected_is_estimate: bool = False
    # Evidence is a list of exact source excerpts. A before-validator accepts a
    # legacy scalar string too, because some chat models ignore the requested shape.
    people_affected_evidence: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("people_affected_evidence", mode="before")
    @classmethod
    def coerce_people_evidence_to_list(cls, value):
        if value is None:
            return []
        if isinstance(value, str):
            return [value] if value.strip() else []
        return value
    needs: list[NeedType] = Field(default_factory=list)
    urgency_indicators: list[str] = Field(default_factory=list, max_length=30)
    life_threat_mentioned: bool = False
    missing_fields: list[str] = Field(default_factory=list, max_length=30)
    uncertainties: list[str] = Field(default_factory=list, max_length=30)


class PriorityAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    priority: PriorityLevel
    rule_id: str
    rationale: str
    life_threat_protected: bool
    requires_coordinator_attention: bool = True


class NormalizedIncident(IncidentExtraction):
    """Extraction plus server-authored provenance and code-authored priority."""
    source: dict[str, Any]
    priority_assessment: PriorityAssessment
