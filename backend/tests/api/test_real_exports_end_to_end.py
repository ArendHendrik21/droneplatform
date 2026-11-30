"""A real DJI Agras export through the whole pipeline: upload, Celery-style
processing, normalized Flight with provenance, coverage, and an Application
record prefilled from it (fixtures/dji-agras/agms-demo)."""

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


async def test_real_dji_export_end_to_end(api_client: httpx.AsyncClient, mint_token, make_org_member) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job = await api_client.post("/api/v1/jobs", json={"reference": "Iowa demo"}, headers=headers)
    job_id = job.json()["id"]

    upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files={"file": (DJI_FILE.name, DJI_FILE.read_bytes(), "application/vnd.google-earth.kml+xml")},
        headers=headers,
    )
    assert upload.status_code == 202, upload.text
    await _run_flight_parse(uuid.UUID(upload.json()["processing_run"]["id"]), member["org_id"])

    [summary] = (await api_client.get(f"/api/v1/jobs/{job_id}/flights", headers=headers)).json()
    # The job page's flight list carries the figures and the file-name time.
    assert summary["duration_seconds"] == 461.899
    assert summary["application_volume_liters"] == 38.441
    assert summary["covered_area_m2"] > 10_000
    assert summary["filename_timestamp"] == "2025-10-01T05:34:22"
    assert summary["started_at"] is None
    flight = (await api_client.get(f"/api/v1/flights/{summary['id']}", headers=headers)).json()

    assert flight["source_format"] == "dji_kml"
    assert flight["parser_version"] == "2"
    assert flight["aircraft_identifier"] == "1581F6BU5237T0C1N0AA"
    assert flight["duration_seconds"] == 461.899
    assert flight["application_volume_liters"] == 38.441
    assert flight["started_at"] is None
    # The flight page shows the same file-name time as the job page.
    assert flight["filename_timestamp"] == "2025-10-01T05:34:22"
    # Coverage is calculable from the route and Route Spacing alone.
    assert flight["covered_area_m2"] is not None and flight["covered_area_m2"] > 10_000
    assert "start_time_from_filename_timezone_unverified" in flight["quality_warnings"]
    assert "duration_unavailable: start or end timestamp missing" not in flight["quality_warnings"]

    provenance = (await api_client.get(f"/api/v1/flights/{summary['id']}/provenance", headers=headers)).json()
    volume = next(p for p in provenance if p["field_name"] == "application_volume_liters")
    assert (volume["source_value"], volume["source_unit"]) == ("38441", "mL")
    assert (volume["normalized_value"], volume["normalized_unit"]) == ("38.441", "L")

    record = await api_client.post(
        f"/api/v1/jobs/{job_id}/application-records", json={"prefill_from_flights": True}, headers=headers
    )
    assert record.status_code == 201
    body = record.json()
    assert body["quantity_applied_value"] == 38.441
    assert body["quantity_applied_unit"] == "L"
    assert body["area_treated_m2"] == flight["covered_area_m2"]
    assert body["applicator_name"] == "Danny Fobian"
    assert body["equipment"] == "DJI (1581F6BU5237T0C1N0AA)"
    # No usable start time: date stays empty and the note says why.
    assert body["application_date"] is None
    assert any("Date and start time" in note for note in body["prefill_notes"])
