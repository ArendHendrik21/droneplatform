"""Proves migration 0009 (flight_type on flights) backfills a genuinely
pre-existing row correctly, not just that a freshly-created row gets a
default. PROJECT_SPEC.md §24: every Flight that existed before this
migration was produced by a parser that only ever handles application-type
(spray/spread) sources, so 'application' is the only correct backfill value
- this test proves the migration actually performs that backfill, not that
it merely lets a NOT NULL constraint slide through unchecked.
"""

import asyncio
import uuid
from pathlib import Path

from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import command
from app.config.settings import get_settings
from tests.integration.conftest import requires_database

pytestmark = requires_database

_BACKEND_DIR = Path(__file__).resolve().parent.parent.parent


def _alembic_config() -> Config:
    cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(_BACKEND_DIR / "alembic"))
    return cfg


async def test_existing_flight_is_backfilled_to_application_on_migration() -> None:
    settings = get_settings()
    # The migrations role, not app_user/RLS-scoped db_session - this test
    # manipulates schema (downgrade/upgrade) and needs to insert a row
    # shaped like the pre-0009 schema, which the current Flight ORM class
    # (already updated for flight_type) cannot express - raw SQL only.
    engine = create_async_engine(settings.migrations_database_url)
    cfg = _alembic_config()

    # alembic/env.py's async migration runner does its own asyncio.run(),
    # which cannot nest inside this already-running pytest-asyncio event
    # loop - run the blocking alembic command in its own thread instead.
    await asyncio.to_thread(command.downgrade, cfg, "-1")
    try:
        org_id, job_id, run_id, flight_id = (
            uuid.uuid4(),
            uuid.uuid4(),
            uuid.uuid4(),
            uuid.uuid4(),
        )
        async with engine.begin() as conn:
            await conn.execute(
                text("INSERT INTO organizations (id, name, slug) VALUES (:id, 'Test Org', :slug)"),
                {"id": org_id, "slug": f"org-{org_id.hex[:8]}"},
            )
            await conn.execute(
                text(
                    "INSERT INTO jobs (id, organization_id, reference) "
                    "VALUES (:id, :org_id, 'Pre-existing job')"
                ),
                {"id": job_id, "org_id": org_id},
            )
            await conn.execute(
                text(
                    "INSERT INTO processing_runs (id, organization_id, job_id, task_type) "
                    "VALUES (:id, :org_id, :job_id, 'flight_parse')"
                ),
                {"id": run_id, "org_id": org_id, "job_id": job_id},
            )
            await conn.execute(
                text(
                    "INSERT INTO flights "
                    "(id, organization_id, job_id, processing_run_id, source_format, parser_version) "
                    "VALUES (:id, :org_id, :job_id, :run_id, 'dji_kml', '1')"
                ),
                {"id": flight_id, "org_id": org_id, "job_id": job_id, "run_id": run_id},
            )

        # The migration under test - simulates deploying 0009 against a
        # database that already has real Flight rows from before it existed.
        await asyncio.to_thread(command.upgrade, cfg, "head")

        async with engine.connect() as conn:
            result = await conn.execute(
                text("SELECT flight_type FROM flights WHERE id = :id"), {"id": flight_id}
            )
            assert result.scalar_one() == "application"
    finally:
        # Always leave the schema at head, even if an assertion above fails,
        # so this test cannot leave the shared dev/CI database mid-migration
        # for whatever runs next.
        await asyncio.to_thread(command.upgrade, cfg, "head")
        await engine.dispose()
