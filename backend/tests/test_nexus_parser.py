import pytest

from app.schemas.incident import IncidentExtraction
from app.services.nexus_service import _extract_json_object, _sanitize_people_affected


def test_parse_plain_json():
    assert _extract_json_object('{"people_affected": 5}') == {"people_affected": 5}


def test_parse_json_wrapped_in_markdown():
    result = _extract_json_object('Here is the result:\n```json\n{"people_affected": 5}\n```')
    assert result["people_affected"] == 5


def test_reject_non_json_response():
    with pytest.raises(ValueError):
        _extract_json_object("I cannot process this report.")


def test_sanitize_count_when_nexus_puts_evidence_list_in_numeric_field():
    payload = {
        "people_affected": ["family of five"],
        "people_affected_evidence": ["family of five"],
        "people_affected_is_estimate": False,
        "missing_fields": ["people_affected"],
        "uncertainties": [],
    }
    result = _sanitize_people_affected(
        payload, "Family of five stranded on a rooftop, Ward 12."
    )
    assert result["people_affected"] == 5
    assert result["people_affected_evidence"] == ["Family of five"]
    assert result["people_affected_is_estimate"] is False
    assert "people_affected" not in result["missing_fields"]
    assert any("recovered from an explicit phrase" in item for item in result["uncertainties"])
    validated = IncidentExtraction.model_validate(result)
    assert validated.people_affected == 5


def test_sanitize_count_rejects_model_phrase_when_source_has_no_explicit_count():
    payload = {
        "people_affected": ["many people"],
        "people_affected_evidence": ["many people"],
        "missing_fields": [],
        "uncertainties": [],
    }
    result = _sanitize_people_affected(payload, "Many residents need drinking water.")
    assert result["people_affected"] is None
    assert "people_affected" in result["missing_fields"]
    assert any("count left unknown" in item for item in result["uncertainties"])


def test_sanitize_count_preserves_valid_integer():
    payload = {"people_affected": 5, "uncertainties": []}
    result = _sanitize_people_affected(payload, "Family of five stranded.")
    assert result["people_affected"] == 5
