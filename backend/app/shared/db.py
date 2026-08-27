import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config.settings import get_settings
from app.shared import model_registry  # noqa: F401

_settings = get_settings()

engine: AsyncEngine = create_async_engine(
    _settings.database_url,
    pool_size=_settings.database_pool_size,
    max_overflow=_settings.database_max_overflow,
    pool_pre_ping=True,
    echo=False,
)

async_session_factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


async def get_db_session() -> AsyncGenerator[AsyncSession]:
    """Per-request session. One transaction per request: commits on success,
    rolls back on any exception. RLS session variables (see set_tenant_context)
    are transaction-scoped via SET LOCAL, so they never leak across requests
    even though connections are pooled (ARCHITECTURE.md §13).
    """
    async with async_session_factory() as session, session.begin():
        yield session


async def set_tenant_context(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID | None,
    user_id: uuid.UUID | None = None,
) -> None:
    """Set the request-scoped Postgres session variables that RLS policies key on.

    Must be called within the same transaction that subsequent tenant-scoped
    queries run in (SET LOCAL is transaction-scoped). Passing organization_id=None
    intentionally leaves the GUC unset so RLS fails closed (ARCHITECTURE.md §13).
    """
    await session.execute(
        text("SELECT set_config('app.current_user_id', :val, true)"),
        {"val": str(user_id) if user_id else ""},
    )
    await session.execute(
        text("SELECT set_config('app.current_org_id', :val, true)"),
        {"val": str(organization_id) if organization_id else ""},
    )


@asynccontextmanager
async def tenant_session(
    organization_id: uuid.UUID, user_id: uuid.UUID | None = None
) -> AsyncGenerator[AsyncSession]:
    """One fresh transaction, tenant-scoped from the first statement. Used by
    Celery workers (ARCHITECTURE.md §13, §17): each task opens its own session
    rather than reusing a request-scoped one, and each call to this context
    manager is its own transaction/commit so a caller can make processing
    progress (e.g. a stage change) visible to other connections before the
    whole task finishes - a new pooled connection may back each transaction,
    so the GUC is re-armed every time, never assumed to persist.
    """
    async with async_session_factory() as session, session.begin():
        await set_tenant_context(session, organization_id=organization_id, user_id=user_id)
        yield session
