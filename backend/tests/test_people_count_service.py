from app.schemas.incident import IncidentExtraction
from app.services.normalization_service import _apply_source_evidence_guards
from app.services.people_count_service import extract_explicit_people_count


def test_extracts_family_of_five_from_original_source():
    result = extract_explicit_people_count("Family of five stranded on a rooftop, Ward 12.")
    assert result.count == 5
    assert result.evidence == ["Family of five"]
    assert result.is_estimate is False
    assert result.conflict is False


def test_extracts_digit_count_and_marks_approximation():
    result = extract_explicit_people_count("Around 20 people need drinking water at a school.")
    assert result.count == 20
    assert result.is_estimate is True


def test_extracts_compound_number_words():
    result = extract_explicit_people_count("Twenty-five people are sheltering in the school.")
    assert result.count == 25


def test_conflicting_explicit_total_counts_remain_unknown():
    result = extract_explicit_people_count("Five people are at Ward 1 and seven people are at Ward 2.")
    assert result.count is None
    assert result.conflict is True


def test_recovers_count_when_model_supplies_quote_but_omits_numeric_value():
    extraction = IncidentExtraction(
        people_affected=None,
        people_affected_evidence=["family of five"],
    )
    _apply_source_evidence_guards(extraction, "Family of five stranded on a rooftop, Ward 12.")
    assert extraction.people_affected == 5
    assert extraction.people_affected_evidence == ["Family of five"]
    assert "people_affected" not in extraction.missing_fields


def test_source_count_overrides_model_count_when_model_disagrees():
    extraction = IncidentExtraction(
        people_affected=6,
        people_affected_evidence=["family of five"],
    )
    _apply_source_evidence_guards(extraction, "Family of five stranded on a rooftop, Ward 12.")
    assert extraction.people_affected == 5
    assert extraction.uncertainties


def test_conflicting_source_counts_are_not_silently_resolved():
    extraction = IncidentExtraction(people_affected=5)
    _apply_source_evidence_guards(
        extraction,
        "Five people are at Ward 1 and seven people are at Ward 2.",
    )
    assert extraction.people_affected is None
    assert "people_affected" in extraction.missing_fields
