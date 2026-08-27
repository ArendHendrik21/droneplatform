import os
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"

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
