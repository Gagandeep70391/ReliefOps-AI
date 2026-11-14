from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from sqlalchemy.pool import StaticPool


def test_initial_migration_creates_every_application_table():
    backend_dir = Path(__file__).resolve().parents[1]
    config = Config(str(backend_dir / "alembic.ini"))
    engine = create_engine("sqlite://", poolclass=StaticPool)
    try:
        with engine.connect() as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            table_names = set(inspect(connection).get_table_names())
            assert {
                "reports", "media_assets", "duplicate_reviews", "incident_groups",
                "incident_group_reports", "resources", "resource_assignments",
                "dispatch_recommendations", "resource_status_events", "users",
                "situation_summaries", "audio_briefing_artifacts", "shift_handovers",
                "location_verifications", "alembic_version",
            } <= table_names
            command.check(config)
            command.downgrade(config, "base")
            assert set(inspect(connection).get_table_names()) <= {"alembic_version"}
    finally:
        engine.dispose()
