import pytest
from pydantic import ValidationError

from app.schemas.duplicate import DuplicateDecisionRequest, DuplicateDecisionInput
from app.services.duplicate_service import DuplicateLLMAssessment


def test_duplicate_assessment_accepts_is_duplicate_alias():
    result = DuplicateLLMAssessment.model_validate({
        "is_duplicate": True,
        "confidence": 0.91,
        "reasoning": "Both reports describe the same family on the same rooftop.",
        "evidence": ["family of five"],
    })
    assert result.likely_duplicate is True
    assert result.confidence == 0.91


def test_duplicate_assessment_rejects_out_of_range_confidence():
    with pytest.raises(ValidationError):
        DuplicateLLMAssessment.model_validate({
            "likely_duplicate": True,
            "confidence": 1.5,
            "reasoning": "Invalid confidence",
        })


def test_coordinator_decision_allows_server_authenticated_reviewer():
    result = DuplicateDecisionRequest(decision=DuplicateDecisionInput.CONFIRM_DUPLICATE)
    assert result.reviewed_by is None


def test_coordinator_decision_accepts_valid_confirmation():
    result = DuplicateDecisionRequest(
        decision=DuplicateDecisionInput.CONFIRM_DUPLICATE,
        reviewed_by="Control Room Operator",
    )
    assert result.decision == DuplicateDecisionInput.CONFIRM_DUPLICATE
