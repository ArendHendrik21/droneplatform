"""PUT /flights/{id}/flight-type: the operator says whether a flight sprayed
(FLIGHT_DATA_SPEC.md §7 "otherwise from operator input"); the choice
survives reprocessing and the flight's application data follows it."""

import uuid
from pathlib import Path

import httpx

from app.processing.tasks import _run_flight_parse
from tests.integration.conftest import requires_database

pytestmark = requires_database

DJI_FILE = (
    Path(__file__).parent.parent.parent.parent
    / "fixtures" / "dji-agras" / "agms-demo" / "Demo Drone_20251001053422_R2907227239.kml"
)


async def _uploaded_flight(api_client, mint_token, make_org_member) -> tuple[dict, dict, str]:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = (await api_client.post("/api/v1/jobs", json={"reference": "Type"}, headers=headers)).json()["id"]
    upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files={"file": (DJI_FILE.name, DJI_FILE.read_bytes(), "application/xml")},
        headers=headers,
    )
    await _run_flight_parse(uuid.UUID(upload.json()["processing_run"]["id"]), member["org_id"])
    [summary] = (await api_client.get(f"/api/v1/jobs/{job_id}/flights", headers=headers)).json()
    return member, headers, summary["id"]


async def _set_type(api_client, headers, member, flight_id: str, flight_type: str) -> None:
    response = await api_client.put(
        f"/api/v1/flights/{flight_id}/flight-type", json={"flight_type": flight_type}, headers=headers
    )
    assert response.status_code == 202, response.text
    await _run_flight_parse(uuid.UUID(response.json()["processing_run"]["id"]), member["org_id"])


async def test_reconnaissance_choice_drops_application_data_and_survives_reprocess(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers, flight_id = await _uploaded_flight(api_client, mint_token, make_org_member)
    before = (await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers)).json()
    assert before["flight_type"] == "application"
    assert before["application_volume_liters"] == 38.441

    await _set_type(api_client, headers, member, flight_id, "reconnaissance")
    after = (await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers)).json()
    assert after["flight_type"] == "reconnaissance"
    assert after["application_volume_liters"] is None
    assert after["covered_area_m2"] is None

    provenance = (await api_client.get(f"/api/v1/flights/{flight_id}/provenance", headers=headers)).json()
    choice = [p for p in provenance if p["field_name"] == "flight_type"]
    assert choice and choice[-1]["derivation_type"] == "user_entered"
    assert choice[-1]["normalized_value"] == "reconnaissance"

    # A plain reprocess keeps the operator's choice.
    reprocess = await api_client.post(f"/api/v1/flights/{flight_id}/reprocess", headers=headers)
    await _run_flight_parse(uuid.UUID(reprocess.json()["processing_run"]["id"]), member["org_id"])
    again = (await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers)).json()
    assert again["flight_type"] == "reconnaissance"

    # And back: the application data returns from the unchanged source file.
    await _set_type(api_client, headers, member, flight_id, "application")
    restored = (await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers)).json()
    assert restored["flight_type"] == "application"
    assert restored["application_volume_liters"] == 38.441


async def test_no_change_while_a_run_is_in_progress(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers, flight_id = await _uploaded_flight(api_client, mint_token, make_org_member)
    first = await api_client.put(
        f"/api/v1/flights/{flight_id}/flight-type", json={"flight_type": "reconnaissance"}, headers=headers
    )
    assert first.status_code == 202
    second = await api_client.put(
        f"/api/v1/flights/{flight_id}/flight-type", json={"flight_type": "application"}, headers=headers
    )
    assert second.status_code == 409
    flight = (await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers)).json()
    assert flight["flight_type"] == "reconnaissance"


async def test_unknown_type_is_refused(api_client: httpx.AsyncClient, mint_token, make_org_member) -> None:
    _, headers, flight_id = await _uploaded_flight(api_client, mint_token, make_org_member)
    response = await api_client.put(
        f"/api/v1/flights/{flight_id}/flight-type", json={"flight_type": "spraying"}, headers=headers
    )
    assert response.status_code == 422
