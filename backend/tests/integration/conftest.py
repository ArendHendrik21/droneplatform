"""Integration tests require a real PostgreSQL+PostGIS instance with the
migrations applied (docker-compose up, then `alembic upgrade head`) - never a
SQLite/mock substitute (ARCHITECTURE.md §1, TESTING.md §9). They are skipped
automatically if DATABASE_URL is not reachable, so `pytest tests/unit` stays
fast and dependency-free while `pytest` (the whole suite) exercises RLS for
real once infrastructure is available.
"""

import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.organizations.models import Organization
from app.shared import model_registry  # noqa: F401
from app.shared.db import set_tenant_context
from app.users.models import OrganizationMember, OrganizationRole, User


def _database_reachable() -> bool:
    import asyncio

    async def _check() -> bool:
        settings = get_settings()
        engine = create_async_engine(settings.database_url)
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False
        finally:
            await engine.dispose()

    try:
        return asyncio.run(_check())
    except Exception:
        return False


requires_database = pytest.mark.skipif(
    not _database_reachable(), reason="PostgreSQL is not reachable - run `docker compose up` first"
)


@pytest_asyncio.fixture
async def db_session():
    settings = get_settings()
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        yield session
    await engine.dispose()


@pytest_asyncio.fixture
async def two_organizations(db_session: AsyncSession):
    """Two orgs + one user each, inserted via the owner/migrations connection
    so RLS (which governs the app_user-scoped `db_session` fixture) does not
    block test setup - mirrors how seed_dev_org.py bootstraps real tenants.
    """
    settings = get_settings()
    owner_engine = create_async_engine(settings.migrations_database_url)
    owner_session_factory = async_sessionmaker(owner_engine, expire_on_commit=False)

    org_a_id, org_b_id = uuid.uuid4(), uuid.uuid4()
    user_a_id, user_b_id = uuid.uuid4(), uuid.uuid4()

    async with owner_session_factory() as session, session.begin():
        org_a = Organization(id=org_a_id, name="Org A", slug=f"org-a-{org_a_id.hex[:8]}")
        org_b = Organization(id=org_b_id, name="Org B", slug=f"org-b-{org_b_id.hex[:8]}")
        session.add_all([org_a, org_b])
        session.add(User(id=user_a_id, email=f"a-{user_a_id.hex[:8]}@example.com"))
        session.add(User(id=user_b_id, email=f"b-{user_b_id.hex[:8]}@example.com"))
        await session.flush()
        session.add(
            OrganizationMember(organization_id=org_a_id, user_id=user_a_id, role=OrganizationRole.OWNER)
        )
        session.add(
            OrganizationMember(organization_id=org_b_id, user_id=user_b_id, role=OrganizationRole.OWNER)
        )

    await owner_engine.dispose()
    return {"org_a_id": org_a_id, "org_b_id": org_b_id, "user_a_id": user_a_id, "user_b_id": user_b_id}


async def scoped(session: AsyncSession, *, organization_id: uuid.UUID, user_id: uuid.UUID) -> None:
    await set_tenant_context(session, organization_id=organization_id, user_id=user_id)
