"""Unit tests for report intake validation (no database or Nexus key required)."""
import pytest
from pydantic import ValidationError

from app.schemas.report import ReportCreate, ReportSourceType


def test_text_report_requires_nonblank_text():
    with pytest.raises(ValidationError):
        ReportCreate(source_type=ReportSourceType.TEXT, raw_text="   ")


def test_valid_text_report_is_accepted():
    report = ReportCreate(
        source_type=ReportSourceType.TEXT,
        raw_text="Family of five stranded on a rooftop, Ward 12.",
    )
    assert report.source_type == ReportSourceType.TEXT
    assert report.raw_text.startswith("Family of five")


def test_non_text_report_can_be_registered_without_transcript():
    report = ReportCreate(source_type=ReportSourceType.IMAGE, source_description="Flooded road photo")
    assert report.source_type == ReportSourceType.IMAGE
    assert report.raw_text is None
