from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.duplicate import IncidentGroup, IncidentGroupReport
from app.models.report import Report, ReportSourceType, ReportStatus
from app.models.resource import (
    AssignmentStatus,
    DispatchRecommendationStatus,
    Resource,
    ResourceAssignment,
    ResourceStatus,
    ResourceType,
    ResourceStatusEvent,
)
from app.schemas.resource import DispatchRecommendationCreate
from app.services import resource_service
from app.services.resource_service import DispatchDraft


def make_session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return Session(engine)


def make_report(db, text, normalized=None):
    report = Report(
        source_type=ReportSourceType.TEXT,
        raw_text=text,
        source_description="Synthetic test",
        status=ReportStatus.NEEDS_REVIEW,
        normalized_data=normalized,
        received_at=datetime.now(timezone.utc),
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def normalized_rescue(count=5, raw_priority="P0"):
    return {
        "incident_type": "rescue",
        "needs": ["rescue"],
        "people_affected": count,
        "people_affected_is_estimate": False,
        "life_threat_mentioned": True,
        "priority_assessment": {
            "priority": raw_priority,
            "life_threat_protected": True,
        },
        "location": {"ward": "Ward 12", "verified": False},
    }


def fake_draft(_context, _matches):
    return DispatchDraft(
        recommendation_text="P0 rescue incident. RB-01 is a suitable available option; coordinator approval is required.",
        assumptions=["Five people were reported."],
        risks=["Field access and actual water depth have not been verified."],
    ), {"prompt_tokens": 80, "completion_tokens": 40, "total_tokens": 120}


def create_seed_and_recommendation(db, monkeypatch, report):
    resource_service.seed_demo_resources(db)
    monkeypatch.setattr(resource_service, "_draft_with_nexus", fake_draft)
    return resource_service.create_dispatch_recommendation(
        db, DispatchRecommendationCreate(report_id=report.id)
    )


def test_demo_inventory_is_idempotent_and_does_not_reset_status():
    db = make_session()
    first = resource_service.seed_demo_resources(db)
    assert first["created"] == 8
    assert first["already_present"] == 0

    boat = db.scalar(select(Resource).where(Resource.code == "RB-01"))
    boat.status = ResourceStatus.MAINTENANCE
    db.commit()

    second = resource_service.seed_demo_resources(db)
    assert second["created"] == 0
    assert second["already_present"] == 8
    assert db.scalar(select(Resource).where(Resource.code == "RB-01")).status == ResourceStatus.MAINTENANCE
    db.close()


def test_recommendation_uses_validated_group_data_without_double_counting_and_preserves_life_threat():
    db = make_session()
    report_a = make_report(db, "Family of five stranded on a rooftop, Ward 12.", normalized=None)
    report_b = make_report(db, "Family of five stranded on a rooftop, Ward 12.", normalized=normalized_rescue())
    group = IncidentGroup()
    db.add(group)
    db.flush()
    db.add_all([
        IncidentGroupReport(incident_group_id=group.id, report_id=report_a.id),
        IncidentGroupReport(incident_group_id=group.id, report_id=report_b.id),
    ])
    db.commit()
    resource_service.seed_demo_resources(db)
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(resource_service, "_draft_with_nexus", fake_draft)

    result = resource_service.create_dispatch_recommendation(
        db, DispatchRecommendationCreate(incident_group_id=group.id)
    )

    assert result["priority"] == "P0"
    assert result["life_threat_mentioned"] is True
    assert result["people_affected"] == 5  # max, not 5 + 5
    assert result["status"] == DispatchRecommendationStatus.PENDING
    assert result["ai_draft_status"] == "generated"
    assert any("not been normalised" in text for text in result["assumptions"])
    monkeypatch.undo()
    db.close()


def test_resource_recommendation_includes_suitable_boat_for_five_people(monkeypatch):
    db = make_session()
    report = make_report(db, "Family of five stranded on a rooftop, Ward 12.", normalized_rescue())
    result = create_seed_and_recommendation(db, monkeypatch, report)

    rescue_match = next(item for item in result["resource_matches"] if item["need"] == "rescue")
    assert rescue_match["match_status"] == "suitable_resources_found"
    assert rescue_match["suggested_resource_ids"]
    suggested = db.get(Resource, rescue_match["suggested_resource_ids"][0])
    assert suggested.capacity >= 5
    assert result["resource_shortage"] is False
    assert result["ai_usage"]["total_tokens"] == 120
    db.close()


def test_all_boats_assigned_creates_explicit_p0_resource_shortage(monkeypatch):
    db = make_session()
    report = make_report(db, "Three people trapped on a rooftop in Ward 8.", normalized_rescue(count=3))
    resource_service.seed_demo_resources(db)
    for boat in db.scalars(select(Resource).where(Resource.resource_type == ResourceType.BOAT)).all():
        boat.status = ResourceStatus.ASSIGNED
    db.commit()
    monkeypatch.setattr(resource_service, "_draft_with_nexus", fake_draft)

    result = resource_service.create_dispatch_recommendation(
        db, DispatchRecommendationCreate(report_id=report.id)
    )

    assert result["priority"] == "P0"
    assert result["life_threat_mentioned"] is True
    assert result["resource_shortage"] is True
    assert result["escalation_required"] is True
    assert result["status"] == DispatchRecommendationStatus.RESOURCE_SHORTAGE
    assert not next(item for item in result["resource_matches"] if item["need"] == "rescue")["suggested_resource_ids"]
    db.close()


def test_dispatch_requires_explicit_coordinator_confirmation(monkeypatch):
    db = make_session()
    report = make_report(db, "Family of five stranded on a rooftop, Ward 12.", normalized_rescue())
    result = create_seed_and_recommendation(db, monkeypatch, report)
    recommendation = db.get(resource_service.DispatchRecommendation, result["id"])
    rescue_match = next(item for item in recommendation.resource_matches if item["need"] == "rescue")
    selected_resource_id = rescue_match["suggested_resource_ids"][0]

    with pytest.raises(ValueError, match="confirm_dispatch=true"):
        resource_service.approve_dispatch(
            db, recommendation, resource_ids=[selected_resource_id], approved_by="Coordinator",
            coordinator_note=None, capacity_override_reason=None, confirm_dispatch=False,
        )
    assert db.get(Resource, selected_resource_id).status == ResourceStatus.AVAILABLE
    db.close()


def test_approved_dispatch_atomically_assigns_resource_and_completion_releases_it(monkeypatch):
    db = make_session()
    report = make_report(db, "Family of five stranded on a rooftop, Ward 12.", normalized_rescue())
    result = create_seed_and_recommendation(db, monkeypatch, report)
    recommendation = db.get(resource_service.DispatchRecommendation, result["id"])
    rescue_match = next(item for item in recommendation.resource_matches if item["need"] == "rescue")
    resource_id = rescue_match["suggested_resource_ids"][0]

    assignments = resource_service.approve_dispatch(
        db, recommendation, resource_ids=[resource_id], approved_by="District Coordinator",
        coordinator_note="Approved for rooftop rescue.", capacity_override_reason=None,
        confirm_dispatch=True,
    )
    assert len(assignments) == 1
    assert assignments[0].status == AssignmentStatus.OPEN
    assert db.get(Resource, resource_id).status == ResourceStatus.ASSIGNED
    assert recommendation.status == DispatchRecommendationStatus.APPROVED
    events_after_approval = list(db.scalars(select(ResourceStatusEvent).where(ResourceStatusEvent.resource_id == resource_id).order_by(ResourceStatusEvent.id)).all())
    assert len(events_after_approval) == 1
    assert (events_after_approval[0].previous_status, events_after_approval[0].new_status) == ("available", "assigned")
    assert events_after_approval[0].change_source == "dispatch_approved"

    completed = resource_service.complete_assignment(db, assignments[0], closed_by="Field Team Lead")
    assert completed.status == AssignmentStatus.COMPLETED
    assert db.get(Resource, resource_id).status == ResourceStatus.AVAILABLE
    events_after_completion = list(db.scalars(select(ResourceStatusEvent).where(ResourceStatusEvent.resource_id == resource_id).order_by(ResourceStatusEvent.id)).all())
    assert len(events_after_completion) == 2
    assert (events_after_completion[1].previous_status, events_after_completion[1].new_status) == ("assigned", "available")
    assert events_after_completion[1].changed_by == "Field Team Lead"
    assert events_after_completion[1].change_source == "assignment_completed"
    db.close()


def test_stale_recommendation_cannot_assign_resource_already_claimed_by_another_dispatch(monkeypatch):
    db = make_session()
    report_a = make_report(db, "Family of five stranded on a rooftop, Ward 12.", normalized_rescue())
    report_b = make_report(db, "Four people trapped in a building, Ward 8.", normalized_rescue(count=4))
    resource_service.seed_demo_resources(db)
    monkeypatch.setattr(resource_service, "_draft_with_nexus", fake_draft)
    rec_a_data = resource_service.create_dispatch_recommendation(db, DispatchRecommendationCreate(report_id=report_a.id))
    rec_b_data = resource_service.create_dispatch_recommendation(db, DispatchRecommendationCreate(report_id=report_b.id))
    rec_a = db.get(resource_service.DispatchRecommendation, rec_a_data["id"])
    rec_b = db.get(resource_service.DispatchRecommendation, rec_b_data["id"])
    rb01 = db.scalar(select(Resource).where(Resource.code == "RB-01"))
    # Both recommendations were generated before either assignment.
    assert any(c["resource_id"] == rb01.id for m in rec_a.resource_matches for c in m["candidate_resources"])
    assert any(c["resource_id"] == rb01.id for m in rec_b.resource_matches for c in m["candidate_resources"])

    resource_service.approve_dispatch(
        db, rec_a, resource_ids=[rb01.id], approved_by="Coordinator A",
        coordinator_note="First dispatch.", capacity_override_reason=None, confirm_dispatch=True,
    )
    with pytest.raises(ValueError, match="no longer available"):
        resource_service.approve_dispatch(
            db, rec_b, resource_ids=[rb01.id], approved_by="Coordinator B",
            coordinator_note="Second dispatch.", capacity_override_reason=None, confirm_dispatch=True,
        )
    active = list(db.scalars(select(ResourceAssignment).where(
        ResourceAssignment.resource_id == rb01.id,
        ResourceAssignment.status == AssignmentStatus.OPEN,
    )).all())
    assert len(active) == 1
    db.close()



def test_multiple_boats_can_be_recommended_when_combined_capacity_is_sufficient(monkeypatch):
    db = make_session()
    report = make_report(db, "Fifteen people stranded on a rooftop, Ward 12.", normalized_rescue(count=15))
    result = create_seed_and_recommendation(db, monkeypatch, report)
    rescue_match = next(item for item in result["resource_matches"] if item["need"] == "rescue")
    assert len(rescue_match["suggested_resource_ids"]) == 3
    capacity = sum(db.get(Resource, resource_id).capacity for resource_id in rescue_match["suggested_resource_ids"])
    assert capacity >= 15
    assert result["resource_shortage"] is False
    db.close()


def test_dispatch_recommendation_orm_response_schema_is_valid():
    from app.schemas.resource import DispatchRecommendationRead

    db = make_session()
    report = make_report(db, "Family of five stranded on a rooftop, Ward 12.", normalized_rescue())
    resource_service.seed_demo_resources(db)
    recommendation = resource_service.DispatchRecommendation(
        report_id=report.id,
        priority="P0",
        life_threat_mentioned=True,
        people_affected=5,
        needs=["rescue"],
        resource_matches=[],
        resource_shortage=False,
        assumptions=[],
        ai_draft_status="failed",
        ai_usage={},
        status=DispatchRecommendationStatus.PENDING,
    )
    db.add(recommendation)
    db.commit()
    db.refresh(recommendation)
    parsed = DispatchRecommendationRead.model_validate({
        **{key: getattr(recommendation, key) for key in DispatchRecommendationRead.model_fields if hasattr(recommendation, key)},
        "escalation_required": False,
    })
    assert parsed.id == recommendation.id
    assert parsed.status == DispatchRecommendationStatus.PENDING
    db.close()

def test_dispatch_blocks_when_available_boat_capacity_cannot_cover_people_count(monkeypatch):
    db = make_session()
    report = make_report(db, "Nineteen people stranded on a rooftop, Ward 12.", normalized_rescue(count=19))
    resource_service.seed_demo_resources(db)
    monkeypatch.setattr(resource_service, "_draft_with_nexus", fake_draft)
    result = resource_service.create_dispatch_recommendation(db, DispatchRecommendationCreate(report_id=report.id))
    recommendation = db.get(resource_service.DispatchRecommendation, result["id"])
    assert recommendation.status == DispatchRecommendationStatus.RESOURCE_SHORTAGE
    assert recommendation.resource_shortage is True
    # The recommendation is explicitly escalated; it cannot be overridden into
    # an unsafe dispatch merely by supplying a coordinator note.
    with pytest.raises(ValueError, match="cannot be approved"):
        resource_service.approve_dispatch(
            db, recommendation, resource_ids=[1], approved_by="Coordinator",
            coordinator_note="Urgent", capacity_override_reason="Urgent",
            confirm_dispatch=True,
        )
    assert db.scalar(select(ResourceAssignment)) is None
    db.close()


def test_image_analysis_can_raise_p0_and_add_needs_without_claiming_visible_count_as_total(monkeypatch):
    db = make_session()
    report = Report(
        source_type=ReportSourceType.IMAGE,
        raw_text=None,
        source_description="Synthetic image-only evidence",
        status=ReportStatus.NEEDS_REVIEW,
        normalized_data={
            "image_analysis": {
                "needs": ["rescue"],
                "possible_life_threat": True,
                "visible_people_count": 3,
                "priority_assessment": {
                    "priority": "P0",
                    "life_threat_protected": True,
                },
            }
        },
        received_at=datetime.now(timezone.utc),
    )
    db.add(report)
    db.commit()
    resource_service.seed_demo_resources(db)
    monkeypatch.setattr(resource_service, "_draft_with_nexus", fake_draft)

    result = resource_service.create_dispatch_recommendation(
        db, DispatchRecommendationCreate(report_id=report.id)
    )

    assert result["priority"] == "P0"
    assert result["life_threat_mentioned"] is True
    assert result["people_affected"] is None  # visible count is not treated as total affected
    assert result["resource_shortage"] is False
    rescue = next(item for item in result["resource_matches"] if item["need"] == "rescue")
    assert rescue["coordinator_check_required"] is True
    assert any("Image-visible person counts are not used" in item for item in result["assumptions"])
    db.close()
