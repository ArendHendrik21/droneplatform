"""Calendar subscription link for document end dates
(docs/adr/0017-expiry-calendar.md; SECURITY.md §12).

A calendar app fetches the link on its own schedule and cannot sign in, so
the link carries a long random token. Only its SHA-256 is stored, the link
is shown once, each user has at most one active link, and it can be
revoked or replaced at any time. The feed holds only document kind, title,
issuer, reference and end date of the organization's own permits,
registrations, certificates and insurance: no files, no customer data.
"""

import uuid
from datetime import UTC, datetime

import structlog
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.config.settings import get_settings
from app.documents import calendar
from app.documents.models import CalendarFeed, calendar_feed_tokens
from app.reports.delivery import looks_like_token, new_link_token, token_sha256
from app.shared.db import get_db_session, set_tenant_context

logger = structlog.get_logger(__name__)
router = APIRouter(tags=["calendar"])


class CalendarFeedStatus(BaseModel):
    active: bool
    created_at: datetime | None
    last_fetched_at: datetime | None
    fetch_count: int


class CalendarFeedCreated(BaseModel):
    url: str
    created_at: datetime


def feed_url(token: str) -> str:
    return f"{get_settings().public_app_url.rstrip('/')}/cal/{token}/documents.ics"


async def _active(session: AsyncSession, context: RequestContext) -> CalendarFeed | None:
    return (
        await session.execute(
            select(CalendarFeed).where(
                CalendarFeed.user_id == context.user_id, CalendarFeed.revoked_at.is_(None)
            )
        )
    ).scalar_one_or_none()


async def _revoke(session: AsyncSession, context: RequestContext, feed: CalendarFeed) -> None:
    feed.revoked_at = datetime.now(UTC)
    feed.revoked_by_user_id = context.user_id
    await session.flush()
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="calendar_feed.revoked",
        entity_type="calendar_feed",
        entity_id=feed.id,
        detail={"fetch_count": feed.fetch_count},
    )


@router.get("/calendar-feed", response_model=CalendarFeedStatus)
async def calendar_feed_status(
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> CalendarFeedStatus:
    feed = await _active(session, context)
    if feed is None:
        return CalendarFeedStatus(active=False, created_at=None, last_fetched_at=None, fetch_count=0)
    return CalendarFeedStatus(
        active=True,
        created_at=feed.created_at,
        last_fetched_at=feed.last_fetched_at,
        fetch_count=feed.fetch_count,
    )


@router.post("/calendar-feed", response_model=CalendarFeedCreated, status_code=status.HTTP_201_CREATED)
async def create_calendar_feed(
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> CalendarFeedCreated:
    """A new link; an active one of this user stops working."""
    previous = await _active(session, context)
    if previous is not None:
        await _revoke(session, context, previous)
    feed = CalendarFeed(
        id=uuid.uuid4(), organization_id=context.organization_id, user_id=context.user_id, fetch_count=0
    )
    session.add(feed)
    await session.flush()
    await session.refresh(feed)
    token, digest = new_link_token()
    await session.execute(
        insert(calendar_feed_tokens).values(
            token_sha256=digest, feed_id=feed.id, organization_id=context.organization_id
        )
    )
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="calendar_feed.created",
        entity_type="calendar_feed",
        entity_id=feed.id,
        detail={"replaces": str(previous.id) if previous else None},
    )
    return CalendarFeedCreated(url=feed_url(token), created_at=feed.created_at)


@router.post("/calendar-feed/revoke", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_calendar_feed(
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    feed = await _active(session, context)
    if feed is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No active calendar link")
    await _revoke(session, context, feed)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/public/calendar-feeds/{token}", include_in_schema=False)
async def fetch_calendar_feed(token: str, session: AsyncSession = Depends(get_db_session)) -> Response:
    """A calendar app fetching the link: no login. Unknown tokens answer 404,
    revoked ones 410. Fetches are counted on the feed rather than written to
    the audit log one by one: calendar apps fetch many times a day."""
    if not looks_like_token(token):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Calendar not found")
    resolved = (
        await session.execute(
            text("SELECT feed_id, organization_id FROM resolve_calendar_feed(:digest)"),
            {"digest": token_sha256(token)},
        )
    ).first()
    if resolved is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Calendar not found")
    await set_tenant_context(session, organization_id=resolved.organization_id)
    feed = await session.get(CalendarFeed, resolved.feed_id)
    if feed is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Calendar not found")
    if feed.revoked_at is not None:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Calendar link revoked")

    body = await calendar.expiry_calendar(session, resolved.organization_id)
    feed.last_fetched_at = datetime.now(UTC)
    feed.fetch_count = feed.fetch_count + 1
    await session.flush()
    return Response(
        content=body,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": 'inline; filename="documents.ics"',
            "Cache-Control": "no-store",
            "X-Robots-Tag": "noindex, nofollow",
            "Referrer-Policy": "no-referrer",
        },
    )
