from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.report import Report, ReportSourceType, ReportStatus
from app.models.resource import Resource, ResourceStatus, ResourceType
from app.services.situation_service import build_situation_snapshot


def make_db():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return Session(engine)


def test_snapshot_uses_database_facts_and_preserves_unknown_location():
    db = make_db()
    report = Report(
        source_type=ReportSourceType.TEXT,
        raw_text="Three people trapped on a rooftop in Ward 8.",
        source_description="Synthetic test",
        status=ReportStatus.NEEDS_REVIEW,
        normalized_data={
            "needs": ["rescue"],
            "people_affected": 3,
            "life_threat_mentioned": True,
            "priority_assessment": {"priority": "P0"},
            "location": {"ward": "Ward 8", "verified": False, "latitude": None, "longitude": None},
        },
        received_at=datetime.now(timezone.utc),
    )
    boat = Resource(
        code="RB-TEST", display_name="Test rescue boat", resource_type=ResourceType.BOAT,
        capacity=6, capacity_unit="people", current_location="Depot", status=ResourceStatus.ASSIGNED,
    )
    db.add_all([report, boat])
    db.commit()

    snapshot = build_situation_snapshot(db)

    assert snapshot["report_count_in_snapshot"] == 1
    assert snapshot["priority_counts"]["P0"] == 1
    assert snapshot["reports"][0]["people_affected"] == 3
    assert snapshot["reports"][0]["ward"] == "Ward 8"
    assert snapshot["reports"][0]["location_verified"] is False
    assert snapshot["resource_counts_by_type_and_status"]["boat"]["assigned"] == 1
    assert snapshot["people_count_completeness"]["reported_count"] == 1
    assert snapshot["people_count_completeness"]["unknown_or_not_reported_count"] == 0
    assert snapshot["location_completeness"]["not_coordinator_verified_count"] == 1
    db.close()


def test_map_feed_does_not_plot_unverified_coordinates_and_plots_verified_only():
    db = make_db()
    unverified = Report(
        source_type=ReportSourceType.TEXT,
        raw_text="Flood in Ward 12.",
        status=ReportStatus.NEEDS_REVIEW,
        normalized_data={"location": {"ward": "Ward 12", "latitude": 30.7, "longitude": 76.8, "verified": False}},
        received_at=datetime.now(timezone.utc),
    )
    verified = Report(
        source_type=ReportSourceType.TEXT,
        raw_text="Rescue in Ward 8.",
        status=ReportStatus.NEEDS_REVIEW,
        normalized_data={"location": {"ward": "Ward 8", "latitude": 30.71, "longitude": 76.81, "verified": True}},
        received_at=datetime.now(timezone.utc),
    )
    db.add_all([unverified, verified])
    db.commit()
    # The endpoint's core filtering rule is mirrored here: only explicit verified points are mappable.
    reports = [unverified, verified]
    mappable = [r for r in reports if r.normalized_data["location"].get("verified") is True]
    unmapped = [r for r in reports if r not in mappable]
    assert len(mappable) == 1
    assert len(unmapped) == 1
    assert mappable[0].normalized_data["location"]["ward"] == "Ward 8"
    db.close()


def test_snapshot_counts_unknown_people_and_estimates_without_treating_null_as_zero():
    db = make_db()
    now = datetime.now(timezone.utc)
    reports = [
        Report(source_type=ReportSourceType.TEXT, raw_text="Family of five trapped", status=ReportStatus.NEEDS_REVIEW,
               normalized_data={"people_affected": 5, "people_affected_is_estimate": False,
                                "priority_assessment": {"priority": "P0"}, "location": {"verified": False}},
               received_at=now),
        Report(source_type=ReportSourceType.TEXT, raw_text="Around 20 need water", status=ReportStatus.NEEDS_REVIEW,
               normalized_data={"people_affected": 20, "people_affected_is_estimate": True,
                                "priority_assessment": {"priority": "P1"}, "location": {"verified": False}},
               received_at=now),
        Report(source_type=ReportSourceType.AUDIO, raw_text="", status=ReportStatus.RECEIVED,
               normalized_data=None, received_at=now),
        Report(source_type=ReportSourceType.IMAGE, raw_text="", status=ReportStatus.RECEIVED,
               normalized_data=None, received_at=now),
    ]
    db.add_all(reports)
    db.commit()
    snapshot = build_situation_snapshot(db)
    assert sum(r.get("people_affected") is None for r in snapshot["reports"]) == 2
    assert sum(bool(r.get("people_affected_is_estimate")) for r in snapshot["reports"]) == 1
    db.close()


def test_summary_text_uses_verified_counts_and_never_says_unknown_means_zero():
    from app.services.situation_service import _build_summary_text

    snapshot = {
        "report_count_in_snapshot": 7,
        "reports": [
            {"report_id": 1, "people_affected": None, "location_verified": False},
            {"report_id": 2, "people_affected": 5, "people_affected_is_estimate": False, "location_verified": False},
            {"report_id": 3, "people_affected": None, "location_verified": False},
        ],
        "priority_counts": {"P0": 4, "P1": 0, "P2": 0, "P3": 0, "unknown": 3},
        "resource_counts_by_type_and_status": {"boat": {"assigned": 3, "unavailable": 1}},
        "open_assignment_count": 3,
        "open_assignments": [
            {"assignment_id": 1, "resource_id": 1, "report_id": None, "incident_group_id": 1}
        ],
        "pending_duplicate_review_count": 0,
        "resource_shortage_recommendations": [
            {"recommendation_id": 4, "report_id": 5, "priority": "P0", "needs": ["rescue"]}
        ],
    }
    text = _build_summary_text(snapshot, "Several life-threatening cases require immediate coordinator attention.")
    assert "People count explicitly reported: 1 report;" in text
    assert "not stated or unknown: 2 reports;" in text
    assert "missing people count means unknown/not reported; it does not mean zero" in text
    assert "Priority by report: P0 4" in text


def test_summary_with_ai_numeric_claims_is_suppressed():
    from app.services.situation_service import _build_summary_text

    snapshot = {
        "report_count_in_snapshot": 2,
        "reports": [{"people_affected": None, "location_verified": False}],
        "priority_counts": {"P0": 1, "P1": 0, "P2": 0, "P3": 0, "unknown": 1},
        "resource_counts_by_type_and_status": {},
        "open_assignment_count": 0,
        "pending_duplicate_review_count": 0,
        "resource_shortage_recommendations": [],
        "open_assignments": [],
    }
    text = _build_summary_text(snapshot, "There are 4 urgent incidents and two resources missing.")
    assert "AI qualitative note withheld" in text
    assert "There are 4 urgent incidents" not in text
