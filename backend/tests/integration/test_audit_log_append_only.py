"""Proves the audit_log grants are actually append-only for the runtime
app_user role (ARCHITECTURE.md §21, SECURITY.md §14) - not merely a
convention application code happens to follow.
"""

import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditLogEntry
from app.audit.service import record_audit_event
from tests.integration.conftest import requires_database, scoped

pytestmark = requires_database


async def test_audit_entry_can_be_inserted_and_read(db_session: AsyncSession, two_organizations) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    await record_audit_event(
        db_session, organization_id=org_id, actor_user_id=user_id, event_type="test.event"
    )
    await db_session.flush()

    result = await db_session.execute(select(AuditLogEntry).where(AuditLogEntry.event_type == "test.event"))
    assert result.scalars().first() is not None


async def test_app_user_cannot_update_an_audit_entry(db_session: AsyncSession, two_organizations) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    await record_audit_event(
        db_session, organization_id=org_id, actor_user_id=user_id, event_type="test.immutable"
    )
    await db_session.flush()

    with pytest.raises(DBAPIError, match="permission denied"):
        await db_session.execute(
            update(AuditLogEntry)
            .where(AuditLogEntry.event_type == "test.immutable")
            .values(event_type="tampered")
        )
    await db_session.rollback()


async def test_app_user_cannot_delete_an_audit_entry(db_session: AsyncSession, two_organizations) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    await record_audit_event(
        db_session, organization_id=org_id, actor_user_id=user_id, event_type="test.undeletable"
    )
    await db_session.flush()

    with pytest.raises(DBAPIError, match="permission denied"):
        await db_session.execute(delete(AuditLogEntry).where(AuditLogEntry.event_type == "test.undeletable"))
    await db_session.rollback()
