"""Expiry dates of organization documents as an iCalendar file
(docs/adr/0017-expiry-calendar.md).

The operator imports the file into their own calendar, which then reminds
them before a permit, registration, certificate or insurance runs out. The
file is downloaded with the operator's own sign-in; there is no public feed
URL (SECURITY.md §12).

valid_until is the last day a document is valid, so the event sits on that
day. The UID follows the first version of a document, so importing again
after a new version moves the event in calendars that honour UIDs instead of
adding a second one.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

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
        .replace(";", "\;")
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
