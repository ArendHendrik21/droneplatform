"""GET/PATCH /organization (alembic 0011): the organization's time zone, who
may change it, and that existing Application records keep their own zone."""

import httpx

from app.users.models import OrganizationRole
from tests.integration.conftest import requires_database

pytestmark = requires_database

RECORD = {"product_name": "Example Fungicide", "started_at": "2026-06-01T06:30:00+00:00"}


def _auth(mint_token, member) -> dict:
    return {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}


async def test_default_is_amsterdam(api_client: httpx.AsyncClient, mint_token, make_org_member) -> None:
    member = await make_org_member()
    response = await api_client.get("/api/v1/organization", headers=_auth(mint_token, member))
    assert response.status_code == 200
    body = response.json()
    assert body["time_zone"] == "Europe/Amsterdam"
    assert body["can_edit_settings"] is True


async def test_operator_cannot_change_the_time_zone(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member(OrganizationRole.OPERATOR)
    headers = _auth(mint_token, member)
    current = await api_client.get("/api/v1/organization", headers=headers)
    assert current.json()["can_edit_settings"] is False
    response = await api_client.patch(
        "/api/v1/organization", json={"time_zone": "Europe/Rome"}, headers=headers
    )
    assert response.status_code == 403


async def test_unknown_zone_is_refused(api_client: httpx.AsyncClient, mint_token, make_org_member) -> None:
    member = await make_org_member()
    response = await api_client.patch(
        "/api/v1/organization", json={"time_zone": "CET"}, headers=_auth(mint_token, member)
    )
    assert response.status_code == 422


async def test_new_records_use_the_new_zone_and_old_records_keep_theirs(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = _auth(mint_token, member)
    job_id = (await api_client.post("/api/v1/jobs", json={"reference": "TZ"}, headers=headers)).json()["id"]

    before = (
        await api_client.post(f"/api/v1/jobs/{job_id}/application-records", json=RECORD, headers=headers)
    ).json()
    assert before["time_zone"] == "Europe/Amsterdam"

    changed = await api_client.patch(
        "/api/v1/organization", json={"time_zone": "Europe/Athens"}, headers=headers
    )
    assert changed.status_code == 200
    assert changed.json()["time_zone"] == "Europe/Athens"

    after = (
        await api_client.post(f"/api/v1/jobs/{job_id}/application-records", json=RECORD, headers=headers)
    ).json()
    assert after["time_zone"] == "Europe/Athens"

    export = (
        await api_client.get(f"/api/v1/jobs/{job_id}/application-records/export", headers=headers)
    ).json()
    local = {r["record_id"]: (r["time_zone"], r["start_time_local"]) for r in export["records"]}
    # 06:30 UTC is 08:30 in Amsterdam and 09:30 in Athens (summer time).
    assert local[before["id"]] == ("Europe/Amsterdam", "08:30")
    assert local[after["id"]] == ("Europe/Athens", "09:30")


async def test_an_organization_cannot_change_another(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    first, second = await make_org_member(), await make_org_member()
    await api_client.patch(
        "/api/v1/organization", json={"time_zone": "Europe/Lisbon"}, headers=_auth(mint_token, first)
    )
    other = await api_client.get("/api/v1/organization", headers=_auth(mint_token, second))
    assert other.json()["time_zone"] == "Europe/Amsterdam"
