"""GET /jobs/{job_id}/aircraft (docs/adr/0018-multi-aircraft-jobs.md): two
synthetic DJI drones flown by one pilot at the same time, uploaded as their
own AGMS KML exports."""

import json
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from app.processing.tasks import _run_flight_parse
from app.reports.tasks import _run_report_generate
from tests.integration.conftest import requires_database

pytestmark = requires_database

_SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(_SCRIPTS))
import synthetic_flights as sf  # noqa: E402

PARCEL_FILE = _SCRIPTS.parent.parent / "fixtures" / "synthetic" / "illustratief_perceel_dronten.geojson"
DRONES = (("SYNTH T50-01", "SYNTH00000000000T501"), ("SYNTH T50-02", "SYNTH00000000000T502"))


async def _headers(make_org_member, mint_token) -> tuple[dict, dict]:
    member = await make_org_member()
    return {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}, member


async def _upload(api_client, headers, member, job_id, flight, plan, *, record_id, drone) -> None:
    name, serial = drone
    upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files={
            "file": (
                sf.dji_agms_filename(flight, record_id, filename_tz="Asia/Shanghai", aircraft_name=name),
                sf.dji_agms_kml(flight, plan, record_id=record_id, aircraft_name=name, serial=serial),
                "application/xml",
            )
        },
        headers=headers,
    )
    assert upload.status_code == 202, upload.text
    await _run_flight_parse(uuid.UUID(upload.json()["processing_run"]["id"]), member["org_id"])


async def test_two_drones_one_pilot_at_the_same_time(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    headers, member = await _headers(make_org_member, mint_token)
    job_id = (
        await api_client.post("/api/v1/jobs", json={"reference": "Two drones"}, headers=headers)
    ).json()["id"]

    parcel, _ = sf.parcels_from_geojson(json.loads(PARCEL_FILE.read_text(encoding="utf-8")))[0]
    plan = sf.SprayPlan()
    start = datetime(2026, 5, 12, 8, 30, tzinfo=ZoneInfo("Europe/Amsterdam"))
    # The second drone takes off three minutes after the first.
    flights_a = sf.plan_job(parcel, plan=plan, start=start).flights[:2]
    flights_b = sf.plan_job(parcel, plan=plan, start=start + timedelta(minutes=3), seed=1).flights[:2]
    for n, flight in enumerate(flights_a):
        await _upload(api_client, headers, member, job_id, flight, plan, record_id=f"R81{n}", drone=DRONES[0])
    for n, flight in enumerate(flights_b):
        await _upload(api_client, headers, member, job_id, flight, plan, record_id=f"R82{n}", drone=DRONES[1])

    response = await api_client.get(f"/api/v1/jobs/{job_id}/aircraft", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()

    assert [a["nicknames"] for a in body["aircraft"]] == [["SYNTH T50-01"], ["SYNTH T50-02"]]
    assert [a["identifier"] for a in body["aircraft"]] == [serial for _, serial in DRONES]
    for aircraft, flights in zip(body["aircraft"], (flights_a, flights_b), strict=True):
        assert aircraft["application_flight_count"] == 2
        assert aircraft["pilot_names"] == [sf.SYNTHETIC_PILOT]
        assert aircraft["volume_unknown_flight_count"] == 0
        assert aircraft["application_volume_liters"] == pytest.approx(
            sum(round(f.spray_amount_ml) for f in flights) / 1000, rel=1e-6
        )
        assert aircraft["covered_area_m2"] > 0

    # Flight 1 of each drone overlaps, and so does flight 2: AGMS times come
    # from the file names, so the basis says so.
    assert len(body["concurrent_flights"]) == 2
    assert {p["time_basis"] for p in body["concurrent_flights"]} == {"file_name"}
    assert {p["shared_pilot_name"] for p in body["concurrent_flights"]} == {sf.SYNTHETIC_PILOT}
    assert body["signals"] == ["same_pilot_concurrent_aircraft"]
    assert body["unidentified_flight_ids"] == []

    flights = (await api_client.get(f"/api/v1/jobs/{job_id}/flights", headers=headers)).json()
    assert {(f["aircraft_nickname"], f["aircraft_identifier"]) for f in flights} == set(DRONES)

    # The customer report groups the same way, without pilot names.
    created = (await api_client.post(f"/api/v1/jobs/{job_id}/reports", json={}, headers=headers)).json()
    await _run_report_generate(uuid.UUID(created["id"]), member["org_id"])
    report = (await api_client.get(f"/api/v1/reports/{created['id']}", headers=headers)).json()
    assert report["status"] == "ready", report
    section = report["snapshot"]["sections"]["flights"]
    assert [(a["label"], a["identifier"]) for a in section["aircraft"]] == list(DRONES)
    for row, aircraft in zip(section["aircraft"], body["aircraft"], strict=True):
        assert row["flight_count"] == len(aircraft["flight_ids"])
        assert row["application_volume_liters"] == pytest.approx(aircraft["application_volume_liters"])
        assert row["duration_seconds"] == pytest.approx(aircraft["duration_seconds"])
    assert section["unidentified_aircraft_flight_count"] == 0
    # The synthetic files name no model, so the make alone follows the name.
    assert {i["aircraft"] for i in section["items"]} == {f"{name} (DJI)" for name, _ in DRONES}
    assert sf.SYNTHETIC_PILOT not in json.dumps(report["snapshot"])


async def test_unknown_job_is_404_and_empty_job_has_no_aircraft(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    headers, _ = await _headers(make_org_member, mint_token)
    missing = await api_client.get(f"/api/v1/jobs/{uuid.uuid4()}/aircraft", headers=headers)
    assert missing.status_code == 404

    job_id = (
        await api_client.post("/api/v1/jobs", json={"reference": "Empty"}, headers=headers)
    ).json()["id"]
    body = (await api_client.get(f"/api/v1/jobs/{job_id}/aircraft", headers=headers)).json()
    assert body == {
        "aircraft": [],
        "unidentified_flight_ids": [],
        "concurrent_flights": [],
        "incomparable_pair_count": 0,
        "signals": [],
    }


async def test_another_organization_cannot_read_the_aircraft(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    owner_headers, _ = await _headers(make_org_member, mint_token)
    other_headers, _ = await _headers(make_org_member, mint_token)
    job_id = (
        await api_client.post("/api/v1/jobs", json={"reference": "Mine"}, headers=owner_headers)
    ).json()["id"]
    response = await api_client.get(f"/api/v1/jobs/{job_id}/aircraft", headers=other_headers)
    assert response.status_code == 404
