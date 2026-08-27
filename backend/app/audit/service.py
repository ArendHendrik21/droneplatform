import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.models import AuditLogEntry


async def record_audit_event(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    event_type: str,
    entity_type: str | None = None,
    entity_id: uuid.UUID | None = None,
    detail: dict | None = None,
) -> None:
    """Insert-only. There is no update/delete helper for audit entries on purpose
    (ARCHITECTURE.md §21) - the database grants enforce this even if application
    code tried.
    """
    session.add(
        AuditLogEntry(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            detail=detail,
        )
    )
