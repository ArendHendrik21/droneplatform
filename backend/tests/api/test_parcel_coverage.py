"""GET /jobs/{job_id}/parcel-coverage (docs/adr/0006-parcel-coverage.md):
status for each missing piece, and real figures for generated DJI flights
over an imported parcel."""

import json
import sys
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from shapely.geometry import mapping

from app.processing.tasks import _run_flight_parse
from tests.integration.conftest import requires_database

pytestmark = requires_database

_SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(_SCRIPTS))
import synthetic_flights as sf  # noqa: E402

PARCEL_FILE = _SCRIPTS.parent.parent / "fixtures" / "synthetic" / "illustratief_perceel_dronten.geojson"


async def _headers(make_org_member, mint_token) -> dict:
    member = await make_org_member()
    return {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}, member


async def test_status_explains_what_is_missing(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    headers, _ = await _headers(make_org_member, mint_token)
    created = await api_client.post("/api/v1/jobs", json={"reference": "No parcel"}, headers=headers)
    job_id = created.json()["id"]

    response = await api_client.get(f"/api/v1/jobs/{job_id}/parcel-coverage", headers=headers)
    assert response.status_code == 200
    assert response.json()["status"] == "no_property"

    prop = await api_client.post("/api/v1/properties", json={"name": "P"}, headers=headers)
    property_id = prop.json()["id"]
    await api_client.patch(f"/api/v1/jobs/{job_id}", json={"property_id": property_id}, headers=headers)
    body = (await api_client.get(f"/api/v1/jobs/{job_id}/parcel-coverage", headers=headers)).json()
    assert body["status"] == "no_boundary"
    assert body["property_id"] == property_id

    parcel, _ = sf.parcels_from_geojson(json.loads(PARCEL_FILE.read_text(encoding="utf-8")))[0]
    imported = await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/import",
        json={"geometry": mapping(parcel)},
        headers=headers,
    )
    assert imported.status_code in (200, 201), imported.text
    body = (await api_client.get(f"/api/v1/jobs/{job_id}/parcel-coverage", headers=headers)).json()
    assert body["status"] == "no_application_flights"
    assert body["boundary_version"] == 1
    assert [f["properties"]["layer"] for f in body["map"]["features"]] == ["parcel_boundary"]


async def test_generated_flights_cover_the_imported_parcel(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    headers, member = await _headers(make_org_member, mint_token)
    parcel, _ = sf.parcels_from_geojson(json.loads(PARCEL_FILE.read_text(encoding="utf-8")))[0]
    property_id = (
        await api_client.post("/api/v1/properties", json={"name": "Dronten"}, headers=headers)
    ).json()["id"]
    await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/import",
        json={"geometry": mapping(parcel)},
        headers=headers,
    )
    job_id = (
        await api_client.post(
            "/api/v1/jobs", json={"reference": "Dronten", "property_id": property_id}, headers=headers
        )
    ).json()["id"]

    plan = sf.SprayPlan()
    start = datetime(2026, 5, 12, 8, 30, tzinfo=ZoneInfo("Europe/Amsterdam"))
    job = sf.plan_job(parcel, plan=plan, start=start)
    # Upload all but the last flight: a deliberate gap.
    for flight in job.flights[:-1]:
        record_id = f"R{9_000_000_000 + flight.index}"
        name = sf.dji_agms_filename(flight, record_id, filename_tz="Asia/Shanghai")
        upload = await api_client.post(
            "/api/v1/flights/upload",
            data={"job_id": job_id},
            files={"file": (name, sf.dji_agms_kml(flight, plan, record_id=record_id), "application/xml")},
            headers=headers,
        )
        assert upload.status_code == 202, upload.text
        await _run_flight_parse(uuid.UUID(upload.json()["processing_run"]["id"]), member["org_id"])

    body = (await api_client.get(f"/api/v1/jobs/{job_id}/parcel-coverage", headers=headers)).json()

    assert body["status"] == "ok"
    assert body["application_flight_count"] == len(job.flights) - 1
    assert body["parcel_area_m2"] == pytest.approx(job.parcel_area_m2, rel=1e-3)
    missing_share = job.flights[-1].sprayed_area_m2 / job.parcel_area_m2 * 100
    # Roughly the last flight's share is missing (transit lines and the
    # mitred corners make it inexact).
    assert 100 - missing_share - 4 <= body["coverage_percentage"] <= 100 - missing_share + 2
    assert body["uncovered_m2"] > 0.5 * job.flights[-1].sprayed_area_m2
    # DJI coverage is not clipped to a source boundary: no partial-visibility warning.
    assert "outside_spraying_partly_invisible" not in body["warnings"]
    assert len(body["per_flight"]) == len(job.flights) - 1
    layers = {f["properties"]["layer"] for f in body["map"]["features"]}
    assert {"parcel_boundary", "parcel_covered", "parcel_uncovered"} <= layers
    assert body["calculation_crs"] == "EPSG:32631"


async def test_record_prefill_takes_the_area_inside_the_parcel(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    headers, member = await _headers(make_org_member, mint_token)
    parcel, _ = sf.parcels_from_geojson(json.loads(PARCEL_FILE.read_text(encoding="utf-8")))[0]
    prop = await api_client.post("/api/v1/properties", json={"name": "Dronten"}, headers=headers)
    property_id = prop.json()["id"]
    await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/import",
        json={"geometry": mapping(parcel)},
        headers=headers,
    )
    created = await api_client.post(
        "/api/v1/jobs", json={"reference": "Dronten record", "property_id": property_id}, headers=headers
    )
    job_id = created.json()["id"]

    plan = sf.SprayPlan()
    start = datetime(2026, 5, 12, 8, 30, tzinfo=ZoneInfo("Europe/Amsterdam"))
    job = sf.plan_job(parcel, plan=plan, start=start)
    for flight in job.flights[:3]:
        record_id = f"R{9_100_000_000 + flight.index}"
        name = sf.dji_agms_filename(flight, record_id, filename_tz="Asia/Shanghai")
        upload = await api_client.post(
            "/api/v1/flights/upload",
            data={"job_id": job_id},
            files={"file": (name, sf.dji_agms_kml(flight, plan, record_id=record_id), "application/xml")},
            headers=headers,
        )
        await _run_flight_parse(uuid.UUID(upload.json()["processing_run"]["id"]), member["org_id"])

    coverage = (await api_client.get(f"/api/v1/jobs/{job_id}/parcel-coverage", headers=headers)).json()
    record = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/application-records", json={"prefill_from_flights": True}, headers=headers
        )
    ).json()

    assert record["area_treated_m2"] == pytest.approx(coverage["covered_m2"], abs=0.01)
    provenance = record["provenance"]["area_treated_m2"]
    assert provenance["derivation_type"] == "calculated"
    assert provenance["source_format"] == "parcel_coverage"
    assert coverage["boundary_id"] in provenance["source_field"]
