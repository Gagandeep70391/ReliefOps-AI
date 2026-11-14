from app.schemas.incident import IncidentExtraction, IncidentType, NeedType
from app.services.normalization_service import _apply_source_evidence_guards


def test_supported_count_and_location_are_preserved_but_never_verified():
    extraction = IncidentExtraction(
        incident_type=IncidentType.RESCUE,
        people_affected=5,
        people_affected_evidence=["family of five"],
        needs=[NeedType.RESCUE],
        location={
            "description": "Ward 12 rooftop",
            "ward": "Ward 12",
            "verified": True,
            "evidence": ["Ward 12", "rooftop"],
        },
    )

    _apply_source_evidence_guards(extraction, "Family of five stranded on a rooftop, Ward 12.")

    assert extraction.people_affected == 5
    assert extraction.location.ward == "Ward 12"
    assert extraction.location.verified is False


def test_unsupported_count_and_location_are_cleared():
    extraction = IncidentExtraction(
        people_affected=25,
        people_affected_evidence="25 people",
        location={"description": "Government school", "ward": "Ward 9", "evidence": []},
    )

    _apply_source_evidence_guards(extraction, "A volunteer reported people need water at a school.")

    assert extraction.people_affected is None
    assert extraction.location.description is None
    assert extraction.location.ward is None
    assert "people_affected" in extraction.missing_fields
    assert "location" in extraction.missing_fields


def test_legacy_scalar_people_evidence_is_normalized_to_list():
    extraction = IncidentExtraction(
        people_affected=5,
        people_affected_evidence="family of five",
    )

    _apply_source_evidence_guards(extraction, "Family of five stranded on a rooftop, Ward 12.")

    assert extraction.people_affected == 5
    assert extraction.people_affected_evidence == ["Family of five"]


def test_symbolic_field_name_is_not_accepted_as_source_evidence():
    # Some models return a field reference such as "report_text" instead of
    # quoting the actual report. It must not support an extracted people count.
    extraction = IncidentExtraction(
        people_affected=5,
        people_affected_evidence=["report_text"],
    )

    _apply_source_evidence_guards(extraction, "Family stranded on a rooftop, Ward 12.")

    assert extraction.people_affected is None
    assert extraction.people_affected_evidence == []
    assert "people_affected" in extraction.missing_fields


def test_array_people_evidence_with_exact_quote_is_accepted():
    extraction = IncidentExtraction(
        people_affected=5,
        people_affected_evidence=["family of five", "not in source"],
    )

    _apply_source_evidence_guards(extraction, "Family of five stranded on a rooftop, Ward 12.")

    assert extraction.people_affected == 5
    assert extraction.people_affected_evidence == ["Family of five"]


def test_people_count_is_validated_even_when_model_count_is_null():
    extraction = IncidentExtraction(
        people_affected=None,
        people_affected_evidence=["family of five"],
    )
    _apply_source_evidence_guards(extraction, "Family of five stranded on a rooftop, Ward 12.")
    assert extraction.people_affected == 5
    assert extraction.people_affected_evidence == ["Family of five"]
