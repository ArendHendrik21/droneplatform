"""Expiry dates of organization documents as an iCalendar file
(docs/adr/0017-expiry-calendar.md).

Served two ways: through a user's calendar subscription link
(app/api/v1/calendar_feeds.py, within the limits of SECURITY.md §12) and as
a one-off download with the operator's sign-in. The calendar then reminds
the operator before a permit, registration, certificate or insurance runs
out.

valid_until is the last day a document is valid, so the event sits on that
day. The UID follows the first version of a document, so after a renewal
the event moves in calendars that honour UIDs instead of a second one
appearing.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config.settings import get_settings
from app.documents.models import VALIDITY_KINDS, Document
from app.organizations.models import Organization

REMINDERS_DAYS = (30, 7)

KIND_LABEL = {
    "authorization": "Authorization",
    "operator_registration": "Operator registration",
    "certificate": "Certificate",
    "insurance": "Insurance",
}


@dataclass(frozen=True)
class ExpiryEntry:
    uid_id: str
    sequence: int
    kind: str
    title: str
    issued_by: str | None
    reference: str | None
    valid_until: date


def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> str:
    """RFC 5545 §3.1: lines of at most 75 octets, continued with a space."""
    out, current = [], b""
    for char in line:
        encoded = char.encode("utf-8")
        if len(current) + len(encoded) > (75 if not out else 74):
            out.append(current.decode("utf-8"))
            current = b""
        current += encoded
    out.append(current.decode("utf-8"))
    return "\r\n ".join(out)


def render(entries: Iterable[ExpiryEntry], *, organization_name: str, stamp: datetime, domain: str) -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//droneplatform//document expiry//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(f'Document expiry · {organization_name}')}",
    ]
    dtstamp = stamp.strftime("%Y%m%dT%H%M%SZ")
    for entry in entries:
        kind = KIND_LABEL.get(entry.kind, entry.kind)
        details = [f"{kind}: {entry.title}"]
        if entry.issued_by:
            details.append(f"Issued by: {entry.issued_by}")
        if entry.reference:
            details.append(f"Reference: {entry.reference}")
        details.append(f"Last valid day as recorded in the platform: {entry.valid_until.isoformat()}.")
        details.append("Check the document itself and renew it in time.")
        lines += [
            "BEGIN:VEVENT",
            f"UID:document-{entry.uid_id}-expiry@{domain}",
            f"SEQUENCE:{entry.sequence}",
            f"DTSTAMP:{dtstamp}",
            f"DTSTART;VALUE=DATE:{entry.valid_until.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(entry.valid_until + timedelta(days=1)).strftime('%Y%m%d')}",
            f"SUMMARY:{_escape(f'Last valid day: {kind} {entry.title}')}",
            f"DESCRIPTION:{_escape(chr(10).join(details))}",
            "TRANSP:TRANSPARENT",
        ]
        for days in REMINDERS_DAYS:
            lines += [
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                f"TRIGGER:-P{days}D",
                f"DESCRIPTION:{_escape(f'{kind} {entry.title}: last valid day in {days} days')}",
                "END:VALARM",
            ]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"


async def expiry_calendar(session: AsyncSession, organization_id: uuid.UUID) -> str:
    """Last valid days of the organization's current permits, registrations,
    certificates and insurance, with reminders 30 and 7 days before.
    Documents without a recorded end date are not in it; nothing is guessed.
    The session must already be scoped to the organization."""
    rows = (
        (
            await session.execute(
                select(Document).where(
                    Document.customer_id.is_(None),
                    Document.job_id.is_(None),
                    Document.kind.in_(VALIDITY_KINDS),
                )
            )
        )
        .scalars()
        .all()
    )
    by_id = {d.id: d for d in rows}
    entries = []
    for document in sorted(rows, key=lambda d: (d.valid_until or date.max, d.title)):
        if not document.is_current or document.valid_until is None:
            continue
        first, sequence = document, 0
        while first.supersedes_id is not None and first.supersedes_id in by_id:
            first, sequence = by_id[first.supersedes_id], sequence + 1
        entries.append(
            ExpiryEntry(
                uid_id=str(first.id),
                sequence=sequence,
                kind=document.kind.value,
                title=document.title,
                issued_by=document.issued_by,
                reference=document.reference,
                valid_until=document.valid_until,
            )
        )
    organization = await session.get(Organization, organization_id)
    return render(
        entries,
        organization_name=organization.name if organization else "",
        stamp=datetime.now(UTC),
        domain=urlparse(get_settings().public_app_url).hostname or "droneplatform",
    )
