"""End-to-end API authorization checks using an isolated SQLite database."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models as _models  # noqa: F401
from app.core.config import settings
from app.core.security import create_access_token
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.report import Report, ReportSourceType, ReportStatus
from app.models.media import MediaAsset
from app.models.resource import AssignmentStatus, Resource, ResourceAssignment, ResourceStatus
from app.models.user import User
from app.services import resource_service
from app.services.resource_service import DispatchDraft


@pytest.fixture
def api_client(monkeypatch):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with factory() as db:
        users = {
            role: User(
                email=f"{role}@example.test",
                full_name=f"Test {role.title()}",
                password_hash="not-used-by-bearer-test",
                role=role,
                is_active=True,
                token_version=0,
            )
            for role in ("admin", "coordinator", "viewer")
        }
        db.add_all(users.values())
        db.commit()
        for user in users.values():
            db.refresh(user)
        user_ids = {role: user.id for role, user in users.items()}

    monkeypatch.setattr(settings, "auth_secret_key", "api-integration-test-secret-longer-than-32-chars")
    monkeypatch.setattr(settings, "auto_create_tables", False)

    def override_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    tokens = {role: create_access_token(user_id)[0] for role, user_id in user_ids.items()}
    try:
        with TestClient(app) as client:
            yield client, factory, user_ids, tokens
    finally:
        app.dependency_overrides.pop(get_db, None)
        engine.dispose()


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_operational_routes_require_authentication(api_client):
    client, _, _, _ = api_client
    response = client.get("/api/v1/resources")
    assert response.status_code == 401


def test_viewer_can_read_but_cannot_provision_demo_resources(api_client):
    client, _, _, tokens = api_client
    headers = auth(tokens["viewer"])
    assert client.get("/api/v1/resources", headers=headers).status_code == 200
    assert client.post("/api/v1/resources/seed-demo", headers=headers).status_code == 403


def test_coordinator_can_submit_report_but_viewer_cannot(api_client):
    client, _, _, tokens = api_client
    payload = {
        "source_type": "text",
        "raw_text": "Synthetic report for API authorization test.",
        "source_description": "Automated test only",
    }
    allowed = client.post("/api/v1/reports", json=payload, headers=auth(tokens["coordinator"]))
    denied = client.post("/api/v1/reports", json=payload, headers=auth(tokens["viewer"]))
    assert allowed.status_code == 201
    assert denied.status_code == 403


def test_existing_token_uses_current_database_role(api_client):
    client, factory, user_ids, tokens = api_client
    headers = auth(tokens["coordinator"])
    payload = {
        "source_type": "text",
        "raw_text": "A coordinator may submit this synthetic report.",
        "source_description": "Automated test only",
    }
    assert client.post("/api/v1/reports", json=payload, headers=headers).status_code == 201
    with factory() as db:
        user = db.get(User, user_ids["coordinator"])
        user.role = "viewer"
        db.commit()
    response = client.post("/api/v1/reports", json=payload, headers=headers)
    assert response.status_code == 403


def test_admin_account_provisioning_and_deactivation_revoke_access(api_client):
    client, _, _, tokens = api_client
    create_payload = {
        "email": "new.viewer@example.test",
        "full_name": "New Viewer",
        "password": "test-password-that-is-long-enough",
        "role": "viewer",
    }
    denied = client.post(
        "/api/v1/auth/users",
        json=create_payload,
        headers=auth(tokens["coordinator"]),
    )
    assert denied.status_code == 403

    created = client.post(
        "/api/v1/auth/users",
        json=create_payload,
        headers=auth(tokens["admin"]),
    )
    assert created.status_code == 201
    account = created.json()
    assert account["role"] == "viewer"
    assert "password_hash" not in account

    login = client.post(
        "/api/v1/auth/login",
        data={"username": create_payload["email"], "password": create_payload["password"]},
    )
    assert login.status_code == 200
    new_token = login.json()["access_token"]
    assert client.get("/api/v1/resources", headers=auth(new_token)).status_code == 200

    deactivated = client.patch(
        f"/api/v1/auth/users/{account['id']}/active",
        json={"is_active": False},
        headers=auth(tokens["admin"]),
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    assert client.get("/api/v1/resources", headers=auth(new_token)).status_code == 401


def test_dispatch_http_requires_coordinator_and_explicit_confirmation(api_client, monkeypatch):
    client, factory, _, tokens = api_client

    def fake_draft(_context, _matches):
        return DispatchDraft(
            recommendation_text="Coordinator review is required.",
            assumptions=["Synthetic integration case."],
            risks=["Field conditions are not verified."],
        ), {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}

    monkeypatch.setattr(resource_service, "_draft_with_nexus", fake_draft)
    with factory() as db:
        report = Report(
            source_type=ReportSourceType.TEXT,
            raw_text="Three people are trapped on a rooftop in Ward 8.",
            source_description="Synthetic dispatch integration case",
            status=ReportStatus.NEEDS_REVIEW,
            normalized_data={
                "incident_type": "rescue",
                "needs": ["rescue"],
                "people_affected": 3,
                "people_affected_is_estimate": False,
                "life_threat_mentioned": True,
                "priority_assessment": {"priority": "P0", "life_threat_protected": True},
                "location": {"ward": "Ward 8", "verified": False},
            },
        )
        db.add(report)
        db.commit()
        db.refresh(report)
        report_id = report.id
        resource_service.seed_demo_resources(db)

    coordinator_headers = auth(tokens["coordinator"])
    recommendation_response = client.post(
        "/api/v1/dispatch-recommendations",
        json={"report_id": report_id},
        headers=coordinator_headers,
    )
    assert recommendation_response.status_code == 201
    recommendation = recommendation_response.json()
    listed_response = client.get(
        "/api/v1/dispatch-recommendations?limit=100",
        headers=coordinator_headers,
    )
    assert listed_response.status_code == 200
    listed = next(item for item in listed_response.json() if item["id"] == recommendation["id"])
    assert listed["escalation_required"] is bool(
        listed["resource_shortage"] and listed["life_threat_mentioned"]
    )
    rescue_match = next(item for item in recommendation["resource_matches"] if item["need"] == "rescue")
    resource_id = rescue_match["suggested_resource_ids"][0]
    approval_url = f"/api/v1/dispatch-recommendations/{recommendation['id']}/approve"

    viewer_response = client.post(
        approval_url,
        json={"resource_ids": [resource_id], "confirm_dispatch": True},
        headers=auth(tokens["viewer"]),
    )
    assert viewer_response.status_code == 403

    unconfirmed = client.post(
        approval_url,
        json={"resource_ids": [resource_id], "confirm_dispatch": False},
        headers=coordinator_headers,
    )
    assert unconfirmed.status_code == 409
    with factory() as db:
        assert db.get(Resource, resource_id).status == ResourceStatus.AVAILABLE
        assert db.query(ResourceAssignment).count() == 0

    approved = client.post(
        approval_url,
        json={"resource_ids": [resource_id], "confirm_dispatch": True},
        headers=coordinator_headers,
    )
    assert approved.status_code == 200
    assignments = approved.json()
    assert len(assignments) == 1
    assert assignments[0]["assigned_by"] == "coordinator@example.test"
    assert assignments[0]["status"] == AssignmentStatus.OPEN.value
    with factory() as db:
        assert db.get(Resource, resource_id).status == ResourceStatus.ASSIGNED


def test_multimodal_upload_http_permissions_and_persistence(api_client, monkeypatch, tmp_path):
    client, factory, _, tokens = api_client
    monkeypatch.setattr(settings, "media_storage_dir", str(tmp_path))
    image_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 24
    audio_bytes = b"RIFF" + b"\x00" * 4 + b"WAVE" + b"\x00" * 24

    for endpoint, filename, mime, payload in (
        ("/api/v1/reports/upload-image", "synthetic.png", "image/png", image_bytes),
        ("/api/v1/reports/upload-audio", "synthetic.wav", "audio/wav", audio_bytes),
    ):
        denied = client.post(
            endpoint,
            headers=auth(tokens["viewer"]),
            files={"file": (filename, payload, mime)},
            data={"source_description": "Synthetic API upload test"},
        )
        assert denied.status_code == 403

        accepted = client.post(
            endpoint,
            headers=auth(tokens["coordinator"]),
            files={"file": (filename, payload, mime)},
            data={"source_description": "Synthetic API upload test"},
        )
        assert accepted.status_code == 201
        body = accepted.json()
        report_id = body["report"]["id"]
        expected_type = "image" if "image" in endpoint else "audio"
        assert body["report"]["source_type"] == expected_type
        assert body["media_asset"]["media_type"] == expected_type

        with factory() as db:
            asset = db.query(MediaAsset).filter_by(report_id=report_id).one()
            stored = Path(settings.media_storage_dir) / asset.storage_key
            assert stored.is_file()
            assert stored.read_bytes() == payload


def test_location_verification_is_coordinator_only_and_map_uses_verified_coordinates(api_client):
    client, factory, _, tokens = api_client
    with factory() as db:
        report = Report(
            source_type=ReportSourceType.TEXT,
            raw_text="Synthetic location verification case.",
            source_description="Automated integration test",
            normalized_data={
                "location": {"ward": "Ward 4", "latitude": 12.4, "longitude": 77.6, "verified": False},
            },
        )
        db.add(report)
        db.commit()
        db.refresh(report)
        report_id = report.id

    payload = {
        "latitude": 12.5,
        "longitude": 77.7,
        "ward": "Ward 4",
        "location_description": "District relief center",
        "verification_note": "Confirmed by the field coordinator",
    }
    path = f"/api/v1/reports/{report_id}/verify-location"
    denied = client.patch(path, json=payload, headers=auth(tokens["viewer"]))
    assert denied.status_code == 403

    verified = client.patch(path, json=payload, headers=auth(tokens["coordinator"]))
    assert verified.status_code == 200
    assert verified.json()["verified_by"] == "coordinator@example.test"

    map_response = client.get("/api/v1/situation/map-data", headers=auth(tokens["viewer"]))
    assert map_response.status_code == 200
    body = map_response.json()
    feature = next(item for item in body["features"] if item["properties"]["report_id"] == report_id)
    assert feature["geometry"]["coordinates"] == [77.7, 12.5]
    assert feature["properties"]["location_verified"] is True
