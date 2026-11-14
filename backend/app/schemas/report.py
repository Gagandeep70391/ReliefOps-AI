"""Request and response schemas for incoming reports."""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator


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


class ReportCreate(BaseModel):
    source_type: ReportSourceType = ReportSourceType.TEXT
    raw_text: str | None = Field(default=None, max_length=12000)
    source_description: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def validate_text_report(self):
        if self.source_type == ReportSourceType.TEXT and not (self.raw_text and self.raw_text.strip()):
            raise ValueError("raw_text is required for a text report")
        if self.raw_text is not None and not self.raw_text.strip():
            raise ValueError("raw_text cannot be blank")
        return self


class ReportRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source_type: ReportSourceType
    raw_text: str | None
    original_filename: str | None
    source_description: str | None
    status: ReportStatus
    normalized_data: dict | None
    received_at: datetime
