"""Request/response schemas for multimodal intake and situation reporting."""
from datetime import datetime
from enum import Enum
from typing import Any
from pydantic import BaseModel, ConfigDict, Field
from app.schemas.report import ReportRead

class MediaAssetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    report_id: int
    media_type: str
    original_filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    processing_status: str
    extracted_text: str | None
    analysis_data: dict[str, Any] | None
    ai_model: str | None
    ai_usage: dict[str, Any]
    error_message: str | None
    created_at: datetime
    updated_at: datetime

class MediaUploadResponse(BaseModel):
    report: ReportRead
    media_asset: MediaAssetRead

class Need(str, Enum):
    RESCUE = "rescue"
    WATER = "water"
    MEDICAL = "medical"
    FOOD = "food"

class ImageAnalysisExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    observations: list[str] = Field(default_factory=list, max_length=30)
    visible_hazards: list[str] = Field(default_factory=list, max_length=30)
    possible_life_threat: bool = False
    visible_people_count: int | None = Field(default=None, ge=0, le=10000)
    needs: list[Need] = Field(default_factory=list)
    visible_location_text: str | None = Field(default=None, max_length=300)
    uncertainties: list[str] = Field(default_factory=list, max_length=30)

class ImageAnalysisResponse(BaseModel):
    report_id: int
    media_asset_id: int
    processing_status: str
    analysis: ImageAnalysisExtraction
    priority_assessment: dict[str, Any]
    normalized_data: dict[str, Any]
    ai_model: str
    ai_usage: dict[str, int]

class AudioTranscriptionResponse(BaseModel):
    report_id: int
    media_asset_id: int
    processing_status: str
    transcript: str
    report_status: str
    normalized_data: dict[str, Any] | None = None
    normalization_error: str | None = None
    ai_model: str
    ai_usage: dict[str, int]

class SituationSummaryCreate(BaseModel):
    created_by: str | None = Field(default=None, max_length=120)
    focus: str | None = Field(default=None, max_length=500)
    report_limit: int = Field(default=100, ge=1, le=200)

class SituationSummaryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    summary_text: str
    source_snapshot: dict[str, Any]
    ai_model: str
    ai_usage: dict[str, Any]
    created_by: str
    created_at: datetime

class AudioBriefingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    summary_id: int
    mime_type: str
    size_bytes: int
    ai_model: str
    voice: str
    usage_reported: bool
    created_at: datetime
    download_url: str

class ShiftHandoverCreate(BaseModel):
    outgoing_coordinator: str | None = Field(default=None, max_length=120)
    incoming_coordinator: str = Field(min_length=2, max_length=120)
    handover_notes: str | None = Field(default=None, max_length=5000)
    report_limit: int = Field(default=100, ge=1, le=200)

class ShiftHandoverRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    summary_id: int
    outgoing_coordinator: str
    incoming_coordinator: str
    handover_notes: str | None
    created_at: datetime
    situation_summary: str


class LocationVerificationRequest(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    ward: str | None = Field(default=None, max_length=100)
    location_description: str | None = Field(default=None, max_length=500)
    verified_by: str | None = Field(default=None, max_length=120)
    verification_note: str | None = Field(default=None, max_length=2000)


class LocationVerificationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    report_id: int
    latitude: float
    longitude: float
    ward: str | None
    location_description: str | None
    verified_by: str
    verification_note: str | None
    created_at: datetime
