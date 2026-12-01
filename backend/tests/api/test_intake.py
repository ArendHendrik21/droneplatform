"""Intake summary after an upload (docs/adr/0014-intake-summary.md)."""

from datetime import UTC, datetime, timedelta

import httpx

from tests.api.test_commercial import _member
from tests.api.test_customer_reports import _job_with_flights
from tests.integration.conftest import requires_database

pytestmark = requires_database


async def test_summary_of_what_an_upload_produced(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    before = datetime.now(UTC) - timedelta(seconds=5)
    job_id = await _job_with_flights(api_client, headers, member)

    response = await api_client.get(
        f"/api/v1/jobs/{job_id}/intake", params={"since": before.isoformat()}, headers=headers
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["done"] is True
    assert [f["status"] for f in body["files"]] == ["succeeded"] * 3
    flights = body["flights"]
    assert flights["count"] == 3 and flights["application"] == 3
    # The synthetic DJI files carry the date only in their names.
    assert flights["first_day"] == flights["last_day"] and flights["days_from_file_names"] is True
    assert flights["aircraft"] and len(flights["flight_ids"]) == 3
    if flights["volume_liters"] is None:
        assert flights["flights_without_volume"] == 3
    assert body["coverage"]["status"] == "ok"
    assert 0 < body["coverage"]["coverage_percentage"] <= 100
    codes = {p["code"] for p in body["open_points"]}
    assert {"application_record", "report", "invoice", "compliance"} <= codes
    assert "flights" not in codes

    # Nothing uploaded since now: an empty, finished summary - no zero volume.
    later = (datetime.now(UTC) + timedelta(seconds=1)).isoformat()
    empty = (
        await api_client.get(f"/api/v1/jobs/{job_id}/intake", params={"since": later}, headers=headers)
    ).json()
    assert empty["files"] == [] and empty["done"] is True
    assert empty["flights"]["count"] == 0 and empty["flights"]["volume_liters"] is None

    _, other = await _member(make_org_member, mint_token)
    assert (
        await api_client.get(f"/api/v1/jobs/{job_id}/intake", params={"since": later}, headers=other)
    ).status_code == 404
