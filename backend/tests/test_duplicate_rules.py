from types import SimpleNamespace

from app.services.duplicate_rules import score_report_pair


def report(text, normalized=None):
    return SimpleNamespace(raw_text=text, normalized_data=normalized or {})


def test_near_identical_reports_are_rule_candidates():
    a = report("Family of five stranded on a rooftop, Ward 12.")
    b = report("Family of five stranded on a rooftop Ward 12")
    score, reasons, candidate = score_report_pair(a, b)
    assert candidate is True
    assert score >= 0.8
    assert "similar_report_wording" in reasons


def test_same_ward_and_incident_terms_can_be_candidate():
    a = report("Family trapped on rooftop after flood", {"location": {"ward": "Ward 12"}, "incident_type": "rescue"})
    b = report("Residents stranded on roof during flooding", {"location": {"ward": "Ward 12"}, "incident_type": "rescue"})
    score, reasons, candidate = score_report_pair(a, b)
    assert candidate is True
    assert "same_extracted_ward" in reasons
    assert score > 0


def test_same_disaster_category_alone_does_not_trigger_candidate():
    a = report("Floodwater blocks Main Street near the market")
    b = report("Floodwater enters a farm shed outside the village")
    _, _, candidate = score_report_pair(a, b)
    assert candidate is False


def test_similar_routine_reports_from_different_wards_are_not_candidates():
    a = report(
        "Ward 4: around 20 residents at Shelter 4 need drinking water.",
        {"location": {"ward": "Ward 4"}, "incident_type": "water", "people_affected": 20},
    )
    b = report(
        "Ward 5: around 21 residents at Shelter 5 need drinking water.",
        {"location": {"ward": "Ward 5"}, "incident_type": "water", "people_affected": 21},
    )
    _, reasons, candidate = score_report_pair(a, b)
    assert candidate is False
    assert "different_extracted_wards" in reasons


def test_near_identical_cross_ward_rescue_can_still_be_reviewed():
    a = report(
        "Family of five stranded on a rooftop, Ward 12.",
        {"location": {"ward": "Ward 12"}, "incident_type": "rescue", "people_affected": 5},
    )
    b = report(
        "Family of five stranded on a rooftop, Ward 13.",
        {"location": {"ward": "Ward 13"}, "incident_type": "rescue", "people_affected": 5},
    )
    _, reasons, candidate = score_report_pair(a, b)
    assert candidate is True
    assert "different_extracted_wards" in reasons


def test_missing_text_is_not_a_candidate():
    a = report(None)
    b = report("Family trapped in house")
    assert score_report_pair(a, b) == (0.0, [], False)


def test_image_only_reports_can_be_compared_after_vision_processing():
    from types import SimpleNamespace

    image_a = SimpleNamespace(
        raw_text=None,
        source_description="Flooded road photo from Ward 12",
        normalized_data={"image_analysis": {
            "observations": ["Road surface is covered by floodwater"],
            "visible_hazards": ["Floodwater blocks the road"],
            "needs": ["rescue"],
        }},
    )
    image_b = SimpleNamespace(
        raw_text=None,
        source_description="Flooded road photo from Ward 12",
        normalized_data={"image_analysis": {
            "observations": ["Road surface is covered by floodwater"],
            "visible_hazards": ["Floodwater blocks the road"],
            "needs": ["rescue"],
        }},
    )
    score, reasons, candidate = score_report_pair(image_a, image_b)
    assert candidate is True
    assert score >= 0.62
    assert "similar_report_wording" in reasons
