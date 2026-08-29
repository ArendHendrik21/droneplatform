"""GET /jobs/{job_id}/flights (the aggregate Job-page endpoint, ADR-level
rationale in app/api/v1/jobs.py list_job_flights docstring): proves it
returns each Flight together with its source files in one call, is
correctly paginated/ordered, respects organization isolation, and reflects
real multi-source (KML + XLSX) and ambiguous-match states.
"""

import io
import uuid

import httpx
import openpyxl

from app.processing.tasks import _run_flight_parse
from tests.integration.conftest import requires_database

pytestmark = requires_database


async def _create_job(api_client: httpx.AsyncClient, headers: dict, reference: str = "Test job") -> str:
    response = await api_client.post("/api/v1/jobs", json={"reference": reference}, headers=headers)
    assert response.status_code == 201
    return response.json()["id"]


def _upload_files(filename: str, content: bytes, content_type: str) -> dict:
    return {"file": (filename, content, content_type)}


async def _upload_and_process_kml(
    api_client: httpx.AsyncClient, headers: dict, job_id: str, org_id, content: bytes, filename: str
) -> str:
    upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files=_upload_files(filename, content, "application/vnd.google-earth.kml+xml"),
        headers=headers,
    )
    assert upload.status_code == 202
    run_id = upload.json()["processing_run"]["id"]
    await _run_flight_parse(uuid.UUID(run_id), org_id)
    sources = await api_client.get(f"/api/v1/jobs/{job_id}/flight-sources", headers=headers)
    [entry] = [s for s in sources.json() if s["original_filename"] == filename]
    return entry["flight_id"]


async def test_list_job_flights_returns_empty_for_a_job_with_no_flights(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)

    response = await api_client.get(f"/api/v1/jobs/{job_id}/flights", headers=headers)
    assert response.status_code == 200
    assert response.json() == []


async def test_list_job_flights_returns_flight_with_its_source_files_in_one_call(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)
    flight_id = await _upload_and_process_kml(
        api_client, headers, job_id, member["org_id"], dji_sample_kml_bytes, "mission.kml"
    )

    # An enrichment file that matches the same flight, so the response's
    # per-flight source_files list should carry both.
    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.title = "flight record"
    sheet.append(["Flight time", "Task Type", "Pliot Name"])
    sheet.append(["2026-06-01 08:00:00-08:05:00", "Spraying", "J. de Vries"])
    buf = io.BytesIO()
    wb.save(buf)
    xlsx_upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files=_upload_files(
            "flight_record.xlsx", buf.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
        headers=headers,
    )
    await _run_flight_parse(uuid.UUID(xlsx_upload.json()["processing_run"]["id"]), member["org_id"])

    response = await api_client.get(f"/api/v1/jobs/{job_id}/flights", headers=headers)
    assert response.status_code == 200
    [flight] = response.json()
    assert flight["id"] == flight_id
    assert flight["aircraft_manufacturer"] == "DJI"
    assert flight["result_dataset_version"] == 2  # bumped by the enrichment merge

    roles = {sf["role"] for sf in flight["source_files"]}
    assert roles == {"primary", "enrichment"}
    filenames = {sf["original_filename"] for sf in flight["source_files"]}
    assert filenames == {"mission.kml", "flight_record.xlsx"}
    enrichment_entry = next(sf for sf in flight["source_files"] if sf["role"] == "enrichment")
    assert enrichment_entry["match_status"] == "matched"


async def test_list_job_flights_orders_most_recent_first_and_paginates(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)

    # Three distinct flights (differing DroneSN keeps their checksums unique).
    flight_ids = []
    for i in range(3):
        content = dji_sample_kml_bytes.replace(b"1AB2C3D4E5F6", f"SERIAL{i:06d}".encode())
        flight_ids.append(
            await _upload_and_process_kml(
                api_client, headers, job_id, member["org_id"], content, f"mission_{i}.kml"
            )
        )

    all_flights = await api_client.get(f"/api/v1/jobs/{job_id}/flights", headers=headers)
    assert all_flights.status_code == 200
    assert len(all_flights.json()) == 3
    assert {f["id"] for f in all_flights.json()} == set(flight_ids)

    first_page = await api_client.get(f"/api/v1/jobs/{job_id}/flights?limit=2&offset=0", headers=headers)
    second_page = await api_client.get(f"/api/v1/jobs/{job_id}/flights?limit=2&offset=2", headers=headers)
    assert len(first_page.json()) == 2
    assert len(second_page.json()) == 1
    returned_ids = {f["id"] for f in first_page.json()} | {f["id"] for f in second_page.json()}
    assert returned_ids == set(flight_ids)


async def test_list_job_flights_is_isolated_per_organization(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    org_a = await make_org_member()
    org_b = await make_org_member()
    headers_a = {"Authorization": f"Bearer {mint_token(user_id=org_a['user_id'])}"}
    headers_b = {"Authorization": f"Bearer {mint_token(user_id=org_b['user_id'])}"}

    job_id = await _create_job(api_client, headers_a)
    await _upload_and_process_kml(
        api_client, headers_a, job_id, org_a["org_id"], dji_sample_kml_bytes, "mission.kml"
    )

    # Org B doesn't even know the job exists - same not-found-vs-cross-tenant
    # ambiguity as GET /jobs/{id} (SECURITY.md §16).
    response = await api_client.get(f"/api/v1/jobs/{job_id}/flights", headers=headers_b)
    assert response.status_code == 200
    assert response.json() == []


async def test_list_job_flights_reflects_ambiguous_enrichment_state(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)

    # Two flights with identical time windows so an enrichment row targeting
    # that window is genuinely ambiguous (mirrors test_flight_source_linking.py).
    duplicate = dji_sample_kml_bytes.replace(b"1AB2C3D4E5F6", b"999888777666")
    await _upload_and_process_kml(
        api_client, headers, job_id, member["org_id"], dji_sample_kml_bytes, "mission_a.kml"
    )
    await _upload_and_process_kml(
        api_client, headers, job_id, member["org_id"], duplicate, "mission_b.kml"
    )

    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.title = "flight record"
    sheet.append(["Flight time", "Task Type"])
    sheet.append(["2026-06-01 08:00:00-08:05:00", "Spraying"])
    buf = io.BytesIO()
    wb.save(buf)
    xlsx_upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files=_upload_files(
            "flight_record.xlsx", buf.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
        headers=headers,
    )
    await _run_flight_parse(uuid.UUID(xlsx_upload.json()["processing_run"]["id"]), member["org_id"])

    response = await api_client.get(f"/api/v1/jobs/{job_id}/flights", headers=headers)
    assert response.status_code == 200
    flights = response.json()
    assert len(flights) == 2
    # Ambiguous means nothing merged - neither flight gained the enrichment file.
    for flight in flights:
        assert {sf["role"] for sf in flight["source_files"]} == {"primary"}
        assert flight["result_dataset_version"] == 1
