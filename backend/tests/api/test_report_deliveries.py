"""Report delivery (PROJECT_SPEC.md §15; SECURITY.md §12;
docs/adr/0008-report-delivery.md): a recorded, immutable event; share links
are unguessable, expiring, revocable, scoped to one version, and every
opening is recorded."""

import hashlib
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.audit.models import AuditLogEntry
from app.config.settings import get_settings
from app.reports.models import ReportDelivery
from app.reports.tasks import _run_report_generate
from tests.integration.conftest import requires_database

pytestmark = requires_database


async def _member(make_org_member, mint_token):
    member = await make_org_member()
    return member, {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}


async def _ready_report(api_client: httpx.AsyncClient, headers: dict, member: dict) -> dict:
    job_id = (
        await api_client.post("/api/v1/jobs", json={"reference": "2026-077"}, headers=headers)
    ).json()["id"]
    created = (await api_client.post(f"/api/v1/jobs/{job_id}/reports", json={}, headers=headers)).json()
    await _run_report_generate(uuid.UUID(created["id"]), member["org_id"])
    return (await api_client.get(f"/api/v1/reports/{created['id']}", headers=headers)).json()


def _token(link_url: str) -> str:
    return link_url.rsplit("/r/", 1)[1]


async def _owner_session_execute(statement, params=None):
    engine = create_async_engine(get_settings().migrations_database_url)
    try:
        async with async_sessionmaker(engine)() as session, session.begin():
            result = await session.execute(statement, params or {})
            return result.all() if getattr(result, "returns_rows", True) else []
    finally:
        await engine.dispose()


async def test_share_link_serves_the_delivered_version_and_records_openings(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    report = await _ready_report(api_client, headers, member)

    created = await api_client.post(
        f"/api/v1/reports/{report['id']}/deliveries",
        json={"channel": "share_link", "recipient": "jansen@example.nl", "link_valid_days": 7},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    delivery = created.json()
    assert delivery["report_version"] == 1
    assert delivery["pdf_sha256"] == report["pdf_sha256"]
    assert delivery["link_status"] == "active"
    assert delivery["link_url"].startswith("http://localhost:3000/r/")
    token = _token(delivery["link_url"])
    assert len(token) >= 40

    # Only the hash is stored, never the token.
    stored = await _owner_session_execute(text("SELECT token_sha256 FROM report_link_tokens"))
    assert (hashlib.sha256(token.encode()).hexdigest(),) in stored
    assert all(token not in row[0] for row in stored)

    # Opened without any login.
    opened = await api_client.get(f"/api/v1/public/report-links/{token}")
    assert opened.status_code == 200
    assert opened.headers["content-type"] == "application/pdf"
    assert opened.headers["cache-control"] == "no-store"
    assert hashlib.sha256(opened.content).hexdigest() == report["pdf_sha256"]
    await api_client.get(f"/api/v1/public/report-links/{token}")

    listed = (await api_client.get(f"/api/v1/reports/{report['id']}/deliveries", headers=headers)).json()
    assert listed[0]["open_count"] == 2
    assert listed[0]["opened_at"] is not None
    assert "link_url" not in listed[0]

    events = await _owner_session_execute(
        select(AuditLogEntry.event_type).where(AuditLogEntry.entity_id == uuid.UUID(delivery["id"]))
    )
    assert [e[0] for e in events].count("report_delivery.opened") == 2


async def test_revoked_expired_and_unknown_links_do_not_serve(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    report = await _ready_report(api_client, headers, member)

    first = (
        await api_client.post(
            f"/api/v1/reports/{report['id']}/deliveries",
            json={"channel": "share_link", "recipient": "a"},
            headers=headers,
        )
    ).json()
    revoked = await api_client.post(f"/api/v1/report-deliveries/{first['id']}/revoke", headers=headers)
    assert revoked.json()["link_status"] == "revoked"
    gone = await api_client.get(f"/api/v1/public/report-links/{_token(first['link_url'])}")
    assert gone.status_code == 410

    second = (
        await api_client.post(
            f"/api/v1/reports/{report['id']}/deliveries",
            json={"channel": "share_link", "recipient": "b"},
            headers=headers,
        )
    ).json()
    await _owner_session_execute(
        update(ReportDelivery)
        .where(ReportDelivery.id == uuid.UUID(second["id"]))
        .values(link_expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    expired = await api_client.get(f"/api/v1/public/report-links/{_token(second['link_url'])}")
    assert expired.status_code == 410

    assert (await api_client.get("/api/v1/public/report-links/" + "x" * 43)).status_code == 404
    assert (await api_client.get("/api/v1/public/report-links/short")).status_code == 404


async def test_deliveries_outside_the_platform_and_validation(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    report = await _ready_report(api_client, headers, member)
    url = f"/api/v1/reports/{report['id']}/deliveries"

    sent = await api_client.post(
        url,
        json={
            "channel": "pdf_sent_by_operator",
            "recipient": "Maatschap Jansen",
            "sent_at": datetime.now(UTC).isoformat(),
            "note": "Per e-mail",
        },
        headers=headers,
    )
    assert sent.status_code == 201, sent.text
    assert sent.json()["link_url"] is None
    assert sent.json()["link_status"] is None
    assert sent.json()["link_expires_at"] is None

    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    before = "2020-01-01T00:00:00+00:00"
    for body in (
        {"channel": "handed_over", "recipient": "x", "sent_at": future},
        {"channel": "handed_over", "recipient": "x", "sent_at": before},
        {"channel": "share_link", "recipient": "x", "sent_at": before},
    ):
        assert (await api_client.post(url, json=body, headers=headers)).status_code == 422, body
    assert (
        await api_client.post(url, json={"channel": "share_link", "recipient": "  "}, headers=headers)
    ).status_code == 422
    assert (
        await api_client.post(
            url, json={"channel": "share_link", "recipient": "x", "link_valid_days": 90}, headers=headers
        )
    ).status_code == 422
    assert (
        await api_client.post(f"/api/v1/report-deliveries/{sent.json()['id']}/revoke", headers=headers)
    ).status_code == 409

    # A report still generating cannot be delivered.
    job_id = (await api_client.post("/api/v1/jobs", json={"reference": "Y"}, headers=headers)).json()["id"]
    pending = (await api_client.post(f"/api/v1/jobs/{job_id}/reports", json={}, headers=headers)).json()
    not_ready = await api_client.post(
        f"/api/v1/reports/{pending['id']}/deliveries",
        json={"channel": "share_link", "recipient": "x"},
        headers=headers,
    )
    assert not_ready.status_code == 409

    # Another organization sees nothing.
    _, other = await _member(make_org_member, mint_token)
    assert (await api_client.get(url, headers=other)).status_code == 404


async def test_what_was_delivered_cannot_be_rewritten(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    report = await _ready_report(api_client, headers, member)
    delivery = (
        await api_client.post(
            f"/api/v1/reports/{report['id']}/deliveries",
            json={"channel": "share_link", "recipient": "jansen@example.nl"},
            headers=headers,
        )
    ).json()

    engine = create_async_engine(get_settings().database_url)  # the application role
    try:
        for statement in (
            update(ReportDelivery)
            .where(ReportDelivery.id == uuid.UUID(delivery["id"]))
            .values(recipient="x"),
            text("DELETE FROM report_deliveries WHERE id = :id").bindparams(id=uuid.UUID(delivery["id"])),
            text("SELECT * FROM report_link_tokens"),
        ):
            async with async_sessionmaker(engine)() as session:
                with pytest.raises(DBAPIError, match="permission denied"):
                    async with session.begin():
                        await session.execute(
                            text("SELECT set_config('app.current_org_id', :org, true)"),
                            {"org": str(member["org_id"])},
                        )
                        await session.execute(statement)
    finally:
        await engine.dispose()
