"""POST /flights/{flight_id}/reprocess (FLIGHT_DATA_SPEC.md §17): reuses the
exact same ProcessingRun/Celery mechanism as upload - creates a new
ProcessingRun against the same, unchanged FlightSourceFile, never a second
processing pathway (see app/api/v1/flights.py reprocess_flight docstring).
"""

import asyncio
import uuid

import httpx

from app.processing.tasks import _run_flight_parse
from tests.integration.conftest import requires_database

pytestmark = requires_database


async def _create_job(api_client: httpx.AsyncClient, headers: dict, reference: str = "Test job") -> str:
    response = await api_client.post("/api/v1/jobs", json={"reference": reference}, headers=headers)
    assert response.status_code == 201
    return response.json()["id"]


def _upload_files(filename: str, content: bytes, content_type: str) -> dict:
    return {"file": (filename, content, content_type)}


async def _upload_and_process(
    api_client: httpx.AsyncClient, headers: dict, job_id: str, org_id, dji_sample_kml_bytes: bytes
) -> str:
    upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files=_upload_files("mission.kml", dji_sample_kml_bytes, "application/vnd.google-earth.kml+xml"),
        headers=headers,
    )
    assert upload.status_code == 202
    run_id = upload.json()["processing_run"]["id"]
    await _run_flight_parse(uuid.UUID(run_id), org_id)

    sources = await api_client.get(f"/api/v1/jobs/{job_id}/flight-sources", headers=headers)
    return sources.json()[0]["flight_id"]


async def test_reprocess_creates_a_new_processing_run_and_rebuilds_the_flight(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes,
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)
    flight_id = await _upload_and_process(
        api_client, headers, job_id, member["org_id"], dji_sample_kml_bytes
    )

    detail_before = await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers)
    assert detail_before.json()["result_dataset_version"] == 1
    original_source_file_id = detail_before.json()["source_files"][0]["source_file_id"]

    reprocess = await api_client.post(f"/api/v1/flights/{flight_id}/reprocess", headers=headers)
    assert reprocess.status_code == 202
    body = reprocess.json()
    assert body["flight_id"] == flight_id
    assert body["source_file_id"] == original_source_file_id
    assert body["processing_run"]["status"] == "pending"
    new_run_id = body["processing_run"]["id"]

    await _run_flight_parse(uuid.UUID(new_run_id), member["org_id"])

    run_status = await api_client.get(f"/api/v1/processing-runs/{new_run_id}", headers=headers)
    assert run_status.json()["status"] == "succeeded"

    detail_after = await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers)
    assert detail_after.json()["result_dataset_version"] == 2
    assert detail_after.json()["id"] == flight_id  # same Flight row, not a duplicate

    # Provenance was rebuilt (deleted + recreated), not duplicated.
    provenance = await api_client.get(f"/api/v1/flights/{flight_id}/provenance", headers=headers)
    field_names = [p["field_name"] for p in provenance.json()]
    assert len(set(field_names)) == len(field_names)  # no duplicate fields
    assert "aircraft_model" in field_names


async def test_reprocess_response_shape(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)
    flight_id = await _upload_and_process(
        api_client, headers, job_id, member["org_id"], dji_sample_kml_bytes
    )

    response = await api_client.post(f"/api/v1/flights/{flight_id}/reprocess", headers=headers)
    assert response.status_code == 202
    body = response.json()
    assert set(body.keys()) == {"flight_id", "source_file_id", "processing_run"}
    assert set(body["processing_run"].keys()) >= {"id", "status", "stage", "attempt", "max_attempts"}


async def test_reprocess_nonexistent_flight_returns_404(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    response = await api_client.post(f"/api/v1/flights/{uuid.uuid4()}/reprocess", headers=headers)
    assert response.status_code == 404


async def test_reprocess_flight_from_another_organization_returns_404(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    org_a = await make_org_member()
    org_b = await make_org_member()
    headers_a = {"Authorization": f"Bearer {mint_token(user_id=org_a['user_id'])}"}
    headers_b = {"Authorization": f"Bearer {mint_token(user_id=org_b['user_id'])}"}

    job_id = await _create_job(api_client, headers_a)
    flight_id = await _upload_and_process(
        api_client, headers_a, job_id, org_a["org_id"], dji_sample_kml_bytes
    )

    response = await api_client.post(f"/api/v1/flights/{flight_id}/reprocess", headers=headers_b)
    assert response.status_code == 404


async def test_reprocess_rejects_a_second_request_while_one_is_in_flight(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)
    flight_id = await _upload_and_process(
        api_client, headers, job_id, member["org_id"], dji_sample_kml_bytes
    )

    first = await api_client.post(f"/api/v1/flights/{flight_id}/reprocess", headers=headers)
    assert first.status_code == 202  # left PENDING - the worker is never invoked in this test

    second = await api_client.post(f"/api/v1/flights/{flight_id}/reprocess", headers=headers)
    assert second.status_code == 409
    assert second.json()["detail"]["processing_run_id"] == first.json()["processing_run"]["id"]

    # Once the in-flight run actually finishes, reprocessing is allowed again.
    await _run_flight_parse(uuid.UUID(first.json()["processing_run"]["id"]), member["org_id"])
    third = await api_client.post(f"/api/v1/flights/{flight_id}/reprocess", headers=headers)
    assert third.status_code == 202


async def test_concurrent_reprocess_requests_only_one_is_accepted(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    """The row-level lock in reprocess_flight() must serialize two truly
    concurrent requests for the same flight, not just two sequential ones."""
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)
    flight_id = await _upload_and_process(
        api_client, headers, job_id, member["org_id"], dji_sample_kml_bytes
    )

    responses = await asyncio.gather(
        api_client.post(f"/api/v1/flights/{flight_id}/reprocess", headers=headers),
        api_client.post(f"/api/v1/flights/{flight_id}/reprocess", headers=headers),
    )
    statuses = sorted(r.status_code for r in responses)
    assert statuses == [202, 409]
