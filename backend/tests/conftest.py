import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from dotenv import load_dotenv

FIXTURES_DIR = Path(__file__).parent / "fixtures"
# The real research fixture lives at repo root, not under tests/fixtures -
# it is shared with docs/research/dji-agras-bronformaten.md and is
# synthetic-but-schema-accurate (see its own _fixture-info sheet).
REPO_ROOT_FIXTURES_DIR = Path(__file__).parent.parent.parent / "fixtures"

# Load the developer's real backend/.env (if any) *before* the placeholder
# fallbacks below, so a real DATABASE_URL wins - not the other way round.
# app.config.settings.Settings itself also reads backend/.env, but pydantic-
# settings gives an already-set OS env var priority over the .env file; the
# os.environ.setdefault() calls below run at collection time (before Settings
# is ever instantiated) and would otherwise silently shadow a real .env value
# with the placeholder, making tests/integration/conftest.py's
# _database_reachable() check always report "unreachable" even when
# `docker compose up` + a real backend/.env are both in place. load_dotenv()
# does not override values already in os.environ and is a no-op if the file
# is absent (e.g. CI), so this only helps - it never masks a real override.
load_dotenv(Path(__file__).parent.parent / ".env")

# Required Settings fields need *some* value to import app.config.settings
# during collection, even for tests that never touch the database/network.
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://app_user:test@localhost:5432/test")
os.environ.setdefault("MIGRATIONS_DATABASE_URL", "postgresql+asyncpg://owner:test@localhost:5432/test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("CELERY_BROKER_URL", "redis://localhost:6379/0")
os.environ.setdefault("CELERY_RESULT_BACKEND", "redis://localhost:6379/1")
os.environ.setdefault("SUPABASE_URL", "https://test.supabase.co")
os.environ.setdefault("SUPABASE_JWKS_URL", "https://test.supabase.co/auth/v1/.well-known/jwks.json")
os.environ.setdefault("STORAGE_ENDPOINT_URL", "http://localhost:9000")
os.environ.setdefault("STORAGE_ACCESS_KEY_ID", "test")
os.environ.setdefault("STORAGE_SECRET_ACCESS_KEY", "test")
os.environ.setdefault("STORAGE_BUCKET", "test-bucket")


@pytest.fixture
def dji_sample_kml_bytes() -> bytes:
    return (FIXTURES_DIR / "dji" / "sample_agras_mission.kml").read_bytes()


@pytest.fixture
def xag_sample_kml_bytes() -> bytes:
    return (FIXTURES_DIR / "xag" / "sample_xag_mission.kml").read_bytes()


@pytest.fixture
def dji_sample_xlsx_bytes() -> bytes:
    return (REPO_ROOT_FIXTURES_DIR / "dji-agras" / "agms_flight_record.xlsx").read_bytes()


@pytest_asyncio.fixture(autouse=True)
async def _dispose_shared_db_engine_after_test() -> AsyncIterator[None]:
    """app.shared.db.engine is a module-level singleton, created once and
    bound to whatever asyncio event loop was current at that moment. Code
    that goes through it directly - tenant_session(), used by
    app.processing.tasks._run_flight_parse, and the FastAPI app's default
    get_db_session dependency - can be left holding pooled connections bound
    to a since-closed per-test event loop, since pytest-asyncio gives each
    test its own loop by default. Disposing the engine after every test
    forces the next test's first use to open fresh connections under its own
    loop (SQLAlchemy's documented guidance for an AsyncEngine that outlives a
    single event loop). A no-op for tests that never touch the database -
    disposing a pool with no open connections is harmless.
    """
    yield
    from app.shared.db import engine as shared_engine

    await shared_engine.dispose()
