"""Job completion through the API (PROJECT_SPEC.md §18, §23;
docs/adr/0011-job-completion.md)."""

import uuid

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from tests.api.test_commercial import AREA_LINE, BILLING, _member
from tests.api.test_customer_reports import _job_with_flights
from tests.integration.conftest import requires_database

pytestmark = requires_database


def _states(body: dict) -> dict[str, tuple[str, str]]:
    return {c["code"]: (c["state"], c["text"]) for c in body["checks"]}


async def test_empty_job_shows_what_is_open_and_completes_only_with_those_points_accepted(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _member(make_org_member, mint_token)
    job_id = (await api_client.post("/api/v1/jobs", json={"reference": "Leeg"}, headers=headers)).json()["id"]

    body = (await api_client.get(f"/api/v1/jobs/{job_id}/completion", headers=headers)).json()
    states = _states(body)
    assert body["status"] == "open" and body["current"] is None
    assert states["flights"] == ("open", "No flights on this job")
    assert states["application_record"][0] == "not_applicable"
    assert states["observations"][0] == "not_applicable"
    assert states["report"] == ("open", "No customer report")
    assert states["quote"][0] == "open"
    assert states["invoice"] == ("open", "No invoice")
    assert states["compliance"][0] == "open"  # no location, work type or registration country
    open_codes = {"flights", "report", "quote", "invoice", "compliance"}

    # Accepting nothing, or the wrong points, is refused and shows what is open.
    refused = await api_client.post(f"/api/v1/jobs/{job_id}/complete", json={}, headers=headers)
    assert refused.status_code == 409
    assert {i["code"] for i in refused.json()["detail"]["open_items"]} == open_codes

    # A recorded choice to skip the quote is shown as skipped, not done (§23).
    await api_client.put(f"/api/v1/jobs/{job_id}/quote-skip", json={"reason": "Vaste prijs"}, headers=headers)
    assert _states((await api_client.get(f"/api/v1/jobs/{job_id}/completion", headers=headers)).json())[
        "quote"
    ] == ("skipped", "Skipped: Vaste prijs")
    stale = await api_client.post(
        f"/api/v1/jobs/{job_id}/complete", json={"acknowledged": sorted(open_codes)}, headers=headers
    )
    assert stale.status_code == 409

    done = await api_client.post(
        f"/api/v1/jobs/{job_id}/complete",
        json={
            "acknowledged": ["compliance", "flights", "invoice", "report"],
            "note": "Klus geannuleerd door regen",
        },
        headers=headers,
    )
    assert done.status_code == 200
    body = done.json()
    assert body["status"] == "completed"
    assert body["current"]["note"] == "Klus geannuleerd door regen"
    assert {i["code"] for i in body["current"]["open_items"]} == {
        "flights",
        "report",
        "invoice",
        "compliance",
    }
    job = (await api_client.get(f"/api/v1/jobs/{job_id}", headers=headers)).json()
    assert job["status"] == "completed"
    again = await api_client.post(
        f"/api/v1/jobs/{job_id}/complete",
        json={"acknowledged": ["flights", "report", "invoice"]},
        headers=headers,
    )
    assert again.status_code == 409

    # Reopening needs a reason; history keeps both.
    assert (
        await api_client.post(f"/api/v1/jobs/{job_id}/reopen", json={"reason": ""}, headers=headers)
    ).status_code == 422
    reopened = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/reopen", json={"reason": "Toch gevlogen"}, headers=headers
        )
    ).json()
    assert reopened["status"] == "open" and reopened["current"] is None
    assert reopened["history"][0]["reopen_reason"] == "Toch gevlogen"
    assert (
        await api_client.post(f"/api/v1/jobs/{job_id}/reopen", json={"reason": "x"}, headers=headers)
    ).status_code == 409

    _, other = await _member(make_org_member, mint_token)
    assert (await api_client.get(f"/api/v1/jobs/{job_id}/completion", headers=other)).status_code == 404


async def test_flown_and_invoiced_job_reports_flights_application_record_and_areas(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = await _job_with_flights(api_client, headers, member)
    await api_client.patch("/api/v1/organization", json=BILLING, headers=headers)

    states = _states((await api_client.get(f"/api/v1/jobs/{job_id}/completion", headers=headers)).json())
    assert states["flights"][0] == "done" and "application" in states["flights"][1]
    assert states["application_record"] == ("open", "No application record on this job")

    # A record that lacks Annex fields stays an open point, naming them.
    await api_client.post(
        f"/api/v1/jobs/{job_id}/application-records",
        json={"product_name": "Example Fungicide", "crop_name": "Winter wheat"},
        headers=headers,
    )
    record_state, record_text = _states(
        (await api_client.get(f"/api/v1/jobs/{job_id}/completion", headers=headers)).json()
    )["application_record"]
    assert record_state == "open" and record_text.startswith("1 record with missing fields: ")
    assert "authorisation number" in record_text

    quote = (
        await api_client.post(f"/api/v1/jobs/{job_id}/quotes", json={"lines": [AREA_LINE]}, headers=headers)
    ).json()
    await api_client.post(f"/api/v1/quotes/{quote['id']}/send", headers=headers)
    await api_client.post(
        f"/api/v1/quotes/{quote['id']}/decision", json={"decision": "accepted"}, headers=headers
    )
    invoice = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/invoices",
            json={"start_from": "executed", "quote_id": quote["id"]},
            headers=headers,
        )
    ).json()
    await api_client.post(f"/api/v1/invoices/{invoice['id']}/issue", headers=headers)

    states = _states((await api_client.get(f"/api/v1/jobs/{job_id}/completion", headers=headers)).json())
    assert states["quote"] == ("done", "Accepted")
    assert states["invoice"] == ("done", "Issued, 1 not yet paid")
    # The quote (15 ha) and the flown area differ by more than 2%.
    assert states["area_difference"][0] == "open"
    assert "Executed area differs from the quote" in states["area_difference"][1]


async def test_completion_history_cannot_be_rewritten_or_deleted(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = (await api_client.post("/api/v1/jobs", json={"reference": "J"}, headers=headers)).json()["id"]
    await api_client.put(f"/api/v1/jobs/{job_id}/quote-skip", json={"reason": "r"}, headers=headers)
    body = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/complete",
            json={"acknowledged": ["compliance", "flights", "invoice", "report"]},
            headers=headers,
        )
    ).json()
    completion_id = uuid.UUID(body["current"]["id"])
    await api_client.post(f"/api/v1/jobs/{job_id}/reopen", json={"reason": "r"}, headers=headers)

    engine = create_async_engine(get_settings().database_url)
    statements = [
        ("UPDATE job_completions SET note = 'x' WHERE id = :id", "permission denied"),
        ("UPDATE job_completions SET reopen_reason = 'y' WHERE id = :id", "already reopened"),
        ("DELETE FROM job_completions WHERE id = :id", "permission denied"),
    ]
    try:
        for sql, error in statements:
            async with async_sessionmaker(engine)() as session:
                with pytest.raises(DBAPIError, match=error):
                    async with session.begin():
                        await session.execute(
                            text("SELECT set_config('app.current_org_id', :org, true)"),
                            {"org": str(member["org_id"])},
                        )
                        await session.execute(text(sql), {"id": completion_id})
    finally:
        await engine.dispose()
