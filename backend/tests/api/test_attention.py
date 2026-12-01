"""What needs attention across the organization (docs/adr/0015-attention.md)."""

import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from tests.api.test_commercial import AREA_LINE, BILLING, _member
from tests.api.test_customer_reports import _job_with_flights
from tests.api.test_documents import _upload
from tests.integration.conftest import requires_database

pytestmark = requires_database


async def test_expiring_documents_overdue_invoices_and_open_points_per_job(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    today = datetime.now(UTC).date()

    empty = (await api_client.get("/api/v1/attention", headers=headers)).json()
    assert empty["documents"] == [] and empty["overdue_invoices"] == [] and empty["jobs"] == []

    for title, until in (
        ("Polis", today + timedelta(days=10)),
        ("Oude vergunning", today - timedelta(days=1)),
    ):
        await api_client.post(
            "/api/v1/documents",
            headers=headers,
            **_upload(kind="insurance", title=title, valid_until=until.isoformat()),
        )
    await api_client.post(
        "/api/v1/documents",
        headers=headers,
        **_upload(kind="certificate", title="Ver weg", valid_until=(today + timedelta(days=200)).isoformat()),
    )
    await api_client.post(
        "/api/v1/documents", headers=headers, **_upload(kind="other", title="Geen geldigheid")
    )

    job_id = await _job_with_flights(api_client, headers, member)
    await api_client.patch("/api/v1/organization", json=BILLING, headers=headers)
    draft = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/invoices", json={"start_from": "manual"}, headers=headers
        )
    ).json()
    await api_client.put(f"/api/v1/invoices/{draft['id']}", json={"lines": [AREA_LINE]}, headers=headers)
    issued = (await api_client.post(f"/api/v1/invoices/{draft['id']}/issue", headers=headers)).json()

    engine = create_async_engine(get_settings().database_url)
    try:
        async with async_sessionmaker(engine)() as session, session.begin():
            await session.execute(
                text("SELECT set_config('app.current_org_id', :org, true)"), {"org": str(member["org_id"])}
            )
            await session.execute(
                text("UPDATE invoices SET due_date = :d WHERE id = :id"),
                {"d": today - timedelta(days=5), "id": uuid.UUID(issued["id"])},
            )
    finally:
        await engine.dispose()

    body = (await api_client.get("/api/v1/attention", headers=headers)).json()
    assert [(d["title"], d["expired"]) for d in body["documents"]] == [
        ("Oude vergunning", True),
        ("Polis", False),
    ]
    assert len(body["overdue_invoices"]) == 1
    overdue = body["overdue_invoices"][0]
    assert overdue["number"] == issued["number"] and overdue["days_overdue"] == 5
    assert overdue["job_reference"] == "2026-041"
    (job,) = body["jobs"]
    assert job["job_id"] == job_id and job["open_count"] == len(job["open_labels"]) > 0
    assert "Compliance checklist" in job["open_labels"]

    # Paid is no longer overdue.
    await api_client.post(f"/api/v1/invoices/{issued['id']}/paid", headers=headers)
    assert (await api_client.get("/api/v1/attention", headers=headers)).json()["overdue_invoices"] == []

    _, other = await _member(make_org_member, mint_token)
    foreign = (await api_client.get("/api/v1/attention", headers=other)).json()
    assert foreign["documents"] == [] and foreign["jobs"] == []
