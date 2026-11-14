"""Run a real MySQL no-double-assignment check in a disposable empty schema.

Requires RELIEFOPS_MYSQL_TEST_URL. The schema name must start with
``reliefops_test_`` and be empty. The runner applies the checked-in Alembic
baseline, exercises two concurrent approvals for one resource, then removes
only the tables it created. It never prints the connection URL or credentials.
"""
from __future__ import annotations

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv


TEST_DATABASE_PREFIX = "reliefops_test_"


def validate_mysql_test_url(raw_url: str | None) -> URL:
    if not raw_url:
        raise ValueError("Set RELIEFOPS_MYSQL_TEST_URL to an isolated test database URL.")
    try:
        url = make_url(raw_url)
    except Exception:
        raise ValueError("RELIEFOPS_MYSQL_TEST_URL is malformed.") from None
    if not (url.drivername.startswith("mysql") or url.drivername.startswith("mariadb")):
        raise ValueError("The disposable test URL must use a MySQL or MariaDB driver.")
    if not url.database or not url.database.startswith(TEST_DATABASE_PREFIX):
        raise ValueError(f"The database name must start with {TEST_DATABASE_PREFIX}.")
    return url


def _draft_stub(context: dict[str, Any], matches: list[Any]):
    from app.services.resource_service import DispatchDraft

    return (
        DispatchDraft(
            recommendation_text=f"Test draft for priority {context['priority']}; approval required.",
            assumptions=["Disposable MySQL concurrency test."],
            risks=["Synthetic data; no field action."],
        ),
        {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    )


def run_concurrency_check(raw_url: str | None) -> dict[str, Any]:
    url = validate_mysql_test_url(raw_url)
    backend_dir = Path(__file__).resolve().parents[1]
    backend_path = str(backend_dir)
    if backend_path not in sys.path:
        sys.path.insert(0, backend_path)
    # Override application configuration in-process. No value is printed.
    os.environ["DATABASE_URL"] = url.render_as_string(hide_password=False)

    from app import models as _models  # noqa: F401
    from app.db.base import Base
    from app.models.report import Report, ReportSourceType
    from app.models.resource import (
        AssignmentStatus,
        Resource,
        ResourceAssignment,
        ResourceStatus,
        ResourceType,
    )
    from app.schemas.resource import DispatchRecommendationCreate
    from app.services import resource_service

    engine = create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=0)
    schema_owned = False
    migrated = False
    original_draft = resource_service._draft_with_nexus
    try:
        existing_tables = set(inspect(engine).get_table_names())
        if existing_tables:
            raise ValueError(
                f"Refusing to use a non-empty test schema ({len(existing_tables)} table(s) found)."
            )
        schema_owned = True

        alembic_config = Config(str(backend_dir / "alembic.ini"))
        command.upgrade(alembic_config, "head")
        migrated = True

        resource_service._draft_with_nexus = _draft_stub
        factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        with factory() as db:
            report = Report(
                source_type=ReportSourceType.TEXT,
                raw_text="Two people are trapped on a rooftop in the test ward.",
                source_description="Disposable MySQL concurrency check",
                normalized_data={
                    "incident_type": "rescue",
                    "needs": ["rescue"],
                    "people_affected": 2,
                    "people_affected_is_estimate": False,
                    "life_threat_mentioned": True,
                    "priority_assessment": {"priority": "P0", "life_threat_protected": True},
                    "location": {"ward": "Test Ward", "verified": False},
                },
            )
            resource = Resource(
                code="TEST-BOAT-01",
                display_name="Disposable test boat",
                resource_type=ResourceType.BOAT,
                capacity=4,
                capacity_unit="people",
                status=ResourceStatus.AVAILABLE,
            )
            db.add_all([report, resource])
            db.commit()
            db.refresh(report)
            db.refresh(resource)
            report_id, resource_id = report.id, resource.id
            recommendation = resource_service.create_dispatch_recommendation(
                db, DispatchRecommendationCreate(report_id=report_id)
            )
            recommendation_id = recommendation["id"]
            if recommendation["resource_shortage"] or not any(
                candidate["resource_id"] == resource_id
                for match in recommendation["resource_matches"]
                for candidate in match["candidate_resources"]
            ):
                raise RuntimeError("The test resource was not offered as a candidate.")

        barrier = Barrier(2)

        def try_approval(actor: str) -> str:
            with factory() as db:
                rec = db.get(resource_service.DispatchRecommendation, recommendation_id)
                if rec is None:
                    return "missing_recommendation"
                barrier.wait(timeout=30)
                try:
                    created = resource_service.approve_dispatch(
                        db,
                        rec,
                        resource_ids=[resource_id],
                        approved_by=actor,
                        coordinator_note="Concurrent MySQL test approval",
                        capacity_override_reason=None,
                        confirm_dispatch=True,
                    )
                    return "assigned" if len(created) == 1 else "unexpected_assignment_count"
                except ValueError:
                    return "rejected"

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(try_approval, ("test-coordinator-a", "test-coordinator-b")))

        with factory() as db:
            stored_resource = db.get(Resource, resource_id)
            open_assignments = list(
                db.scalars(
                    select(ResourceAssignment).where(
                        ResourceAssignment.resource_id == resource_id,
                        ResourceAssignment.status == AssignmentStatus.OPEN,
                    )
                ).all()
            )
            safe = (
                outcomes.count("assigned") == 1
                and outcomes.count("rejected") == 1
                and stored_resource is not None
                and stored_resource.status == ResourceStatus.ASSIGNED
                and len(open_assignments) == 1
            )
        if not safe:
            raise RuntimeError("Concurrent claims did not produce exactly one assignment.")
        fresh_alembic_schema = migrated
        command.downgrade(alembic_config, "base")
        migrated = False
        remaining_tables = set(inspect(engine).get_table_names())
        if remaining_tables - {"alembic_version"}:
            raise RuntimeError("Migration downgrade left unexpected tables.")
        with engine.begin() as connection:
            if "alembic_version" in remaining_tables:
                connection.execute(text("DROP TABLE alembic_version"))
        schema_owned = False
        return {
            "database_dialect": "mysql",
            "schema_prefix_validated": True,
            "fresh_alembic_schema": fresh_alembic_schema,
            "concurrent_approvals": 2,
            "successful_claims": outcomes.count("assigned"),
            "rejected_stale_claims": outcomes.count("rejected"),
            "open_assignments_for_resource": len(open_assignments),
            "double_assignment_invariant_passed": safe,
            "migration_downgrade_passed": not inspect(engine).get_table_names(),
        }
    finally:
        resource_service._draft_with_nexus = original_draft
        if schema_owned:
            try:
                Base.metadata.drop_all(engine)
                with engine.begin() as connection:
                    if "alembic_version" in inspect(connection).get_table_names():
                        connection.execute(text("DROP TABLE alembic_version"))
            except Exception as cleanup_error:
                print("TEST_SCHEMA_CLEANUP_FAILED=" + type(cleanup_error).__name__, file=sys.stderr)
        engine.dispose()


def main() -> int:
    project_env = Path(__file__).resolve().parents[1] / ".env"
    load_dotenv(project_env, override=False)
    try:
        result = run_concurrency_check(os.environ.get("RELIEFOPS_MYSQL_TEST_URL"))
    except ValueError as exc:
        print("MYSQL_CONCURRENCY_CHECK_REFUSED=" + str(exc))
        return 2
    except Exception as exc:
        # Deliberately omit exception text: database-driver messages can include
        # connection details. The test is disposable and may safely be rerun.
        print("MYSQL_CONCURRENCY_CHECK_FAILED=" + type(exc).__name__)
        return 1
    for key, value in result.items():
        print(f"{key}={value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
