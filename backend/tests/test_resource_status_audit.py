from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.models.resource import Resource, ResourceStatus, ResourceType, ResourceStatusEvent
from app.services.resource_service import update_resource_status, list_resource_status_events


def make_db():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return engine, Session(engine)


def test_manual_status_change_is_audited_and_queryable():
    engine, db = make_db()
    resource = Resource(code="RB-AUDIT", display_name="Audit Boat", resource_type=ResourceType.BOAT, capacity=6, capacity_unit="people", current_location="Depot", status=ResourceStatus.AVAILABLE)
    db.add(resource)
    db.commit()
    db.refresh(resource)

    updated = update_resource_status(db, resource.id, ResourceStatus.UNAVAILABLE, changed_by="Coordinator A", note="Safety inspection")
    events = list_resource_status_events(db, resource.id)

    assert updated.status == ResourceStatus.UNAVAILABLE
    assert len(events) == 1
    assert events[0].previous_status == "available"
    assert events[0].new_status == "unavailable"
    assert events[0].changed_by == "Coordinator A"
    assert events[0].note == "Safety inspection"
    assert events[0].change_source == "manual_update"
    db.close(); engine.dispose()


def test_repeating_same_status_does_not_create_duplicate_history():
    engine, db = make_db()
    resource = Resource(code="RB-SAME", display_name="Same Status Boat", resource_type=ResourceType.BOAT, capacity=6, capacity_unit="people", current_location="Depot", status=ResourceStatus.AVAILABLE)
    db.add(resource); db.commit(); db.refresh(resource)
    update_resource_status(db, resource.id, ResourceStatus.AVAILABLE, changed_by="Coordinator A")
    assert list_resource_status_events(db, resource.id) == []
    db.close(); engine.dispose()


def test_assigned_resource_cannot_be_manually_changed_or_audited():
    engine, db = make_db()
    resource = Resource(code="RB-LOCK", display_name="Assigned Boat", resource_type=ResourceType.BOAT, capacity=6, capacity_unit="people", current_location="Ward 12", status=ResourceStatus.ASSIGNED)
    db.add(resource); db.commit(); db.refresh(resource)
    try:
        update_resource_status(db, resource.id, ResourceStatus.AVAILABLE, changed_by="Coordinator A")
    except ValueError as exc:
        assert "completing its dispatch assignment" in str(exc)
    else:
        raise AssertionError("Assigned resource should not be manually released")
    assert list_resource_status_events(db, resource.id) == []
    db.close(); engine.dispose()


def test_missing_resource_history_returns_lookup_error():
    engine, db = make_db()
    try:
        list_resource_status_events(db, 999)
    except LookupError as exc:
        assert "not found" in str(exc).lower()
    else:
        raise AssertionError("Missing resources should not have a history response")
    db.close(); engine.dispose()
