"""Expiry calendar and the planned-date check (docs/adr/0017-expiry-calendar.md)."""

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from app.config.settings import get_settings
from app.documents import calendar
from tests.api.test_commercial import _member
from tests.api.test_documents import PDF_V2, _upload
from tests.api.test_observations import _property
from tests.integration.conftest import requires_database


def _events(body: str) -> list[str]:
    unfolded = body.replace("\r\n ", "")
    return unfolded.split("BEGIN:VEVENT")[1:]


@requires_database
async def test_calendar_holds_current_organization_documents_with_an_end_date(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    insurance = (
        await api_client.post(
            "/api/v1/documents",
            headers=headers,
            **_upload(
                kind="insurance", title="Polis UAS", issued_by="Allianz, Italia", valid_until="2027-03-31"
            ),
        )
    ).json()
    renewed = (
        await api_client.post(
            f"/api/v1/documents/{insurance['id']}/versions",
            headers=headers,
            files={"file": ("polis.pdf", PDF_V2, "application/pdf")},
            data={"valid_until": "2028-03-31"},
        )
    ).json()
    await api_client.post(
        "/api/v1/documents", headers=headers, **_upload(kind="certificate", title="A2 zonder einddatum")
    )
    withdrawn = (
        await api_client.post(
            "/api/v1/documents",
            headers=headers,
            **_upload(kind="authorization", title="Oud", valid_until="2027-01-01"),
        )
    ).json()
    await api_client.post(
        f"/api/v1/documents/{withdrawn['id']}/withdraw", json={"reason": "Vervangen"}, headers=headers
    )

    response = await api_client.get("/api/v1/documents/calendar.ics", headers=headers)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/calendar")
    body = response.text
    assert body.startswith("BEGIN:VCALENDAR\r\n") and body.endswith("END:VCALENDAR\r\n")
    assert all(len(line.encode()) <= 75 for line in body.split("\r\n"))

    [event] = _events(body)
    # The UID follows the first version, so a renewal moves the event.
    assert f"UID:document-{insurance['id']}-expiry@" in event and renewed["supersedes_id"] == insurance["id"]
    assert "SEQUENCE:1" in event
    assert "DTSTART;VALUE=DATE:20280331" in event and "DTEND;VALUE=DATE:20280401" in event
    assert "Allianz\\, Italia" in event
    assert "TRIGGER:-P30D" in event and "TRIGGER:-P7D" in event

    other_member, other_headers = await _member(make_org_member, mint_token)
    other = await api_client.get("/api/v1/documents/calendar.ics", headers=other_headers)
    assert _events(other.text) == []


def test_long_and_special_text_is_escaped_and_folded() -> None:
    from datetime import UTC, date, datetime

    body = calendar.render(
        [
            calendar.ExpiryEntry(
                uid_id="x",
                sequence=0,
                kind="certificate",
                title="Certificato; pilota, è " + "lungo " * 20,
                issued_by=None,
                reference=None,
                valid_until=date(2027, 5, 1),
            )
        ],
        organization_name="Agri",
        stamp=datetime(2026, 12, 1, tzinfo=UTC),
        domain="example.org",
    )
    assert all(len(line.encode()) <= 75 for line in body.split("\r\n"))
    unfolded = body.replace("\r\n ", "")
    assert "Certificato\; pilota\\, è" in unfolded


@requires_database
async def test_a_permit_running_out_before_the_planned_date_is_an_open_point(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    property_id = await _property(api_client, headers)
    job_id = (
        await api_client.post(
            "/api/v1/jobs",
            json={"reference": "Gepland", "property_id": property_id, "planned_date": "2027-05-10"},
            headers=headers,
        )
    ).json()["id"]
    await api_client.post(
        "/api/v1/documents",
        headers=headers,
        **_upload(kind="insurance", title="Polis UAS", valid_until="2027-04-30"),
    )

    def documents_check(body: dict) -> tuple[str, str]:
        check = next(c for c in body["checks"] if c["code"] == "documents")
        return check["state"], check["text"]

    state, text_ = documents_check(
        (await api_client.get(f"/api/v1/jobs/{job_id}/completion", headers=headers)).json()
    )
    assert state == "open"
    assert text_ == "Not valid on the planned date 2027-05-10: Insurance 'Polis UAS' valid until 2027-04-30"

    await api_client.patch(f"/api/v1/jobs/{job_id}", json={"planned_date": "2027-04-30"}, headers=headers)
    state, text_ = documents_check(
        (await api_client.get(f"/api/v1/jobs/{job_id}/completion", headers=headers)).json()
    )
    assert (state, text_) == ("done", "1 document valid on the planned date 2027-04-30")


def _token(url: str) -> str:
    assert url.endswith("/documents.ics") and "/cal/" in url
    return url.split("/cal/")[1].split("/")[0]


@requires_database
async def test_subscription_link_serves_the_calendar_until_replaced_or_revoked(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    await api_client.post(
        "/api/v1/documents",
        headers=headers,
        **_upload(kind="insurance", title="Polis UAS", valid_until="2027-03-31"),
    )
    status_ = (await api_client.get("/api/v1/calendar-feed", headers=headers)).json()
    assert status_["active"] is False

    created = await api_client.post("/api/v1/calendar-feed", headers=headers)
    assert created.status_code == 201
    first = _token(created.json()["url"])

    # No login: the token alone opens it.
    fetched = await api_client.get(f"/api/v1/public/calendar-feeds/{first}")
    assert fetched.status_code == 200 and fetched.headers["cache-control"] == "no-store"
    [event] = _events(fetched.text)
    assert "DTSTART;VALUE=DATE:20270331" in event
    await api_client.get(f"/api/v1/public/calendar-feeds/{first}")
    status_ = (await api_client.get("/api/v1/calendar-feed", headers=headers)).json()
    assert status_["active"] is True and status_["fetch_count"] == 2 and status_["last_fetched_at"]

    # A new link replaces the old one.
    second = _token((await api_client.post("/api/v1/calendar-feed", headers=headers)).json()["url"])
    assert second != first
    assert (await api_client.get(f"/api/v1/public/calendar-feeds/{first}")).status_code == 410
    assert (await api_client.get(f"/api/v1/public/calendar-feeds/{second}")).status_code == 200

    assert (await api_client.post("/api/v1/calendar-feed/revoke", headers=headers)).status_code == 204
    assert (await api_client.get(f"/api/v1/public/calendar-feeds/{second}")).status_code == 410
    assert (await api_client.post("/api/v1/calendar-feed/revoke", headers=headers)).status_code == 404
    assert (await api_client.get("/api/v1/calendar-feed", headers=headers)).json()["active"] is False

    assert (await api_client.get("/api/v1/public/calendar-feeds/" + "x" * 43)).status_code == 404
    assert (await api_client.get("/api/v1/public/calendar-feeds/short")).status_code == 404


@requires_database
async def test_a_link_shows_only_its_own_organization(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    await api_client.post(
        "/api/v1/documents",
        headers=headers,
        **_upload(kind="insurance", title="Van A", valid_until="2027-03-31"),
    )
    other, other_headers = await _member(make_org_member, mint_token)
    token = _token((await api_client.post("/api/v1/calendar-feed", headers=other_headers)).json()["url"])
    body = (await api_client.get(f"/api/v1/public/calendar-feeds/{token}")).text
    assert _events(body) == [] and "Van A" not in body


@requires_database
async def test_the_token_table_cannot_be_read_and_feeds_cannot_be_deleted(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    await api_client.post("/api/v1/calendar-feed", headers=headers)
    engine = create_async_engine(get_settings().database_url)
    try:
        async with engine.connect() as connection:
            with pytest.raises(DBAPIError, match="permission denied"):
                async with connection.begin():
                    await connection.execute(text("SELECT * FROM calendar_feed_tokens"))
            with pytest.raises(DBAPIError, match="permission denied"):
                async with connection.begin():
                    await connection.execute(
                        text("SELECT set_config('app.current_org_id', :org, true)"),
                        {"org": str(member["org_id"])},
                    )
                    await connection.execute(text("DELETE FROM calendar_feeds"))
            with pytest.raises(DBAPIError, match="permission denied"):
                async with connection.begin():
                    await connection.execute(
                        text("SELECT set_config('app.current_org_id', :org, true)"),
                        {"org": str(member["org_id"])},
                    )
                    await connection.execute(text("UPDATE calendar_feeds SET user_id = user_id"))
    finally:
        await engine.dispose()
