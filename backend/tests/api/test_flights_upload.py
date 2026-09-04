"""First end-to-end flight upload and processing flow, proven over the real
HTTP API (TESTING.md §10, §11, §12): create a job, upload a real DJI KML
fixture, let the pipeline run, and read the result back - all through the
same auth-gated routes a real client uses, not by calling internal service
functions directly (that path is already covered by
tests/integration/test_flight_upload_flow.py).

The Celery worker itself runs in a separate process in production
(ARCHITECTURE.md §17) and `.delay()` only enqueues to Redis here - nothing
consumes that queue in tests, so after the HTTP upload we invoke the task's
own async body directly, exactly like the existing task-level integration
test does, to simulate the worker actually picking the job up.
"""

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


async def test_full_upload_and_processing_flow_via_http(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    member = await make_org_member()
    org_id = member["org_id"]
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}

    job_id = await _create_job(api_client, headers)

    upload_response = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files=_upload_files("mission.kml", dji_sample_kml_bytes, "application/vnd.google-earth.kml+xml"),
        headers=headers,
    )
    assert upload_response.status_code == 202
    upload_body = upload_response.json()
    assert upload_body["warnings"] == []
    run_id = upload_body["processing_run"]["id"]
    assert upload_body["processing_run"]["status"] == "pending"

    status_response = await api_client.get(f"/api/v1/processing-runs/{run_id}", headers=headers)
    assert status_response.status_code == 200
    assert status_response.json()["status"] == "pending"

    # Simulates the worker picking the enqueued task up (see module docstring).
    await _run_flight_parse(uuid.UUID(run_id), org_id)

    status_response = await api_client.get(f"/api/v1/processing-runs/{run_id}", headers=headers)
    assert status_response.status_code == 200
    assert status_response.json()["status"] == "succeeded"

    sources_response = await api_client.get(f"/api/v1/jobs/{job_id}/flight-sources", headers=headers)
    assert sources_response.status_code == 200
    [source] = sources_response.json()
    assert source["latest_processing_run_status"] == "succeeded"
    flight_id = source["flight_id"]
    assert flight_id is not None

    detail_response = await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers)
    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["aircraft_manufacturer"] == "DJI"
    assert detail["has_route"] is True
    assert detail["field_area_m2"] is not None
    # PROJECT_SPEC.md §24: the current MVP fallback for every real upload.
    assert detail["flight_type"] == "application"

    map_response = await api_client.get(f"/api/v1/flights/{flight_id}/map", headers=headers)
    assert map_response.status_code == 200
    assert map_response.json()["type"] == "FeatureCollection"
    assert len(map_response.json()["features"]) > 0

    provenance_response = await api_client.get(f"/api/v1/flights/{flight_id}/provenance", headers=headers)
    assert provenance_response.status_code == 200
    derivation_types = {p["derivation_type"] for p in provenance_response.json()}
    assert "source" in derivation_types
    assert "calculated" in derivation_types

    export_response = await api_client.get(f"/api/v1/flights/{flight_id}/export", headers=headers)
    assert export_response.status_code == 200
    assert export_response.json()["aircraft"]["manufacturer"] == "DJI"


async def test_upload_rejects_unsupported_file_type(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)

    response = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files=_upload_files("notes.txt", b"just some text", "text/plain"),
        headers=headers,
    )
    assert response.status_code == 400


async def test_upload_to_nonexistent_job_is_not_found(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}

    response = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": str(uuid.uuid4())},
        files=_upload_files("mission.kml", dji_sample_kml_bytes, "application/vnd.google-earth.kml+xml"),
        headers=headers,
    )
    assert response.status_code == 404


async def test_duplicate_upload_to_same_job_is_rejected_unless_forced(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)
    files = _upload_files("mission.kml", dji_sample_kml_bytes, "application/vnd.google-earth.kml+xml")

    first = await api_client.post(
        "/api/v1/flights/upload", data={"job_id": job_id}, files=files, headers=headers
    )
    assert first.status_code == 202

    second = await api_client.post(
        "/api/v1/flights/upload", data={"job_id": job_id}, files=files, headers=headers
    )
    assert second.status_code == 409
    assert second.json()["detail"]["existing_source_file_id"] == first.json()["source_file_id"]

    forced = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id, "force": "true"},
        files=files,
        headers=headers,
    )
    assert forced.status_code == 202
    assert forced.json()["source_file_id"] != first.json()["source_file_id"]


async def test_duplicate_upload_to_a_different_job_warns_but_succeeds(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_a_id = await _create_job(api_client, headers, reference="Job A")
    job_b_id = await _create_job(api_client, headers, reference="Job B")
    files = _upload_files("mission.kml", dji_sample_kml_bytes, "application/vnd.google-earth.kml+xml")

    first = await api_client.post(
        "/api/v1/flights/upload", data={"job_id": job_a_id}, files=files, headers=headers
    )
    assert first.status_code == 202

    second = await api_client.post(
        "/api/v1/flights/upload", data={"job_id": job_b_id}, files=files, headers=headers
    )
    assert second.status_code == 202
    [warning] = second.json()["warnings"]
    assert warning["code"] == "duplicate_in_other_job"
    assert warning["other_job_ids"] == [job_a_id]


async def test_flight_sources_reflect_detected_source_format_after_processing(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)

    upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files=_upload_files("mission.kml", dji_sample_kml_bytes, "application/vnd.google-earth.kml+xml"),
        headers=headers,
    )
    run_id = upload.json()["processing_run"]["id"]

    sources_before = await api_client.get(f"/api/v1/jobs/{job_id}/flight-sources", headers=headers)
    assert sources_before.json()[0]["source_format"] == "unknown"

    await _run_flight_parse(uuid.UUID(run_id), member["org_id"])

    sources_after = await api_client.get(f"/api/v1/jobs/{job_id}/flight-sources", headers=headers)
    assert sources_after.json()[0]["source_format"] == "dji_kml"


async def test_processing_run_not_found_returns_404(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}

    response = await api_client.get(f"/api/v1/processing-runs/{uuid.uuid4()}", headers=headers)
    assert response.status_code == 404


async def test_xlsx_enrichment_upload_attaches_to_matching_flight(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    """End-to-end HTTP proof of ADR 0002: upload a KML (defines the flight),
    then an XLSX enrichment row whose time window matches it, and confirm the
    flight detail reflects the merge - including that pilot_name is present
    internally but absent from the customer-facing export.
    """
    import io

    import openpyxl

    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)

    kml_upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files=_upload_files("mission.kml", dji_sample_kml_bytes, "application/vnd.google-earth.kml+xml"),
        headers=headers,
    )
    assert kml_upload.status_code == 202
    kml_run_id = kml_upload.json()["processing_run"]["id"]
    await _run_flight_parse(uuid.UUID(kml_run_id), member["org_id"])

    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.title = "flight record"
    sheet.append(["Flight time", "Task Type", "Pliot Name", "Aircraft name", "Battery SN"])
    sheet.append(["2026-06-01 08:00:00-08:05:00", "Spraying", "J. de Vries", "T40-01", "BSN-TEST-0001"])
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
    assert xlsx_upload.status_code == 202
    xlsx_run_id = xlsx_upload.json()["processing_run"]["id"]
    await _run_flight_parse(uuid.UUID(xlsx_run_id), member["org_id"])

    xlsx_status = await api_client.get(f"/api/v1/processing-runs/{xlsx_run_id}", headers=headers)
    assert xlsx_status.json()["status"] == "succeeded"

    sources = await api_client.get(f"/api/v1/jobs/{job_id}/flight-sources", headers=headers)
    [kml_source] = [s for s in sources.json() if s["original_filename"] == "mission.kml"]
    flight_id = kml_source["flight_id"]
    assert flight_id is not None

    detail = await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers)
    assert detail.json()["pilot_name"] == "J. de Vries"
    assert len(detail.json()["source_files"]) == 2

    export = await api_client.get(f"/api/v1/flights/{flight_id}/export", headers=headers)
    assert "pilot_name" not in export.json()
    assert "pilot_name" not in export.json().get("aircraft", {})


async def test_xlsx_upload_rejects_non_zip_content(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)

    response = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files=_upload_files("fake.xlsx", b"not actually a zip", "application/octet-stream"),
        headers=headers,
    )
    assert response.status_code == 400


async def test_unmatched_enrichment_row_can_be_manually_attached(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    import io

    import openpyxl

    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)

    kml_upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files=_upload_files("mission.kml", dji_sample_kml_bytes, "application/vnd.google-earth.kml+xml"),
        headers=headers,
    )
    kml_run_id = kml_upload.json()["processing_run"]["id"]
    await _run_flight_parse(uuid.UUID(kml_run_id), member["org_id"])

    sources = await api_client.get(f"/api/v1/jobs/{job_id}/flight-sources", headers=headers)
    flight_id = sources.json()[0]["flight_id"]

    # A time window far outside the KML's gx:Track (08:00-08:05Z) - zero
    # candidates, left unmatched rather than guessed.
    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.title = "flight record"
    sheet.append(["Flight time", "Task Type", "Pliot Name"])
    sheet.append(["2026-06-01 23:00:00-23:05:00", "Spraying", "Unmatched Pilot"])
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
    xlsx_source_file_id = xlsx_upload.json()["source_file_id"]
    xlsx_run_id = xlsx_upload.json()["processing_run"]["id"]
    await _run_flight_parse(uuid.UUID(xlsx_run_id), member["org_id"])

    run_status = await api_client.get(f"/api/v1/processing-runs/{xlsx_run_id}", headers=headers)
    assert run_status.json()["status"] == "failed"
    assert run_status.json()["stage"] == "matching_failed"

    rows = await api_client.get(f"/api/v1/flights/source-files/{xlsx_source_file_id}/rows", headers=headers)
    [row] = rows.json()
    assert row["match_status"] == "unmatched"

    attach = await api_client.post(
        f"/api/v1/flights/source-files/{xlsx_source_file_id}/rows/{row['source_row_index']}/attach",
        json={"flight_id": flight_id},
        headers=headers,
    )
    assert attach.status_code == 200
    assert attach.json()["match_status"] == "matched"
    assert attach.json()["match_method"] == "manual"

    detail = await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers)
    assert detail.json()["pilot_name"] == "Unmatched Pilot"


async def test_attach_enrichment_row_rejects_a_flight_from_a_different_job(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    """Automatic matching only ever considers candidates in the same Job -
    the manual override endpoint must enforce the same boundary."""
    import io

    import openpyxl

    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_a_id = await _create_job(api_client, headers, reference="Job A")
    job_b_id = await _create_job(api_client, headers, reference="Job B")

    # A flight that lives in Job B.
    kml_upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_b_id},
        files=_upload_files("mission.kml", dji_sample_kml_bytes, "application/vnd.google-earth.kml+xml"),
        headers=headers,
    )
    kml_run_id = kml_upload.json()["processing_run"]["id"]
    await _run_flight_parse(uuid.UUID(kml_run_id), member["org_id"])
    sources_b = await api_client.get(f"/api/v1/jobs/{job_b_id}/flight-sources", headers=headers)
    other_job_flight_id = sources_b.json()[0]["flight_id"]

    # An unmatched enrichment row uploaded to Job A.
    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.title = "flight record"
    sheet.append(["Flight time", "Task Type", "Pliot Name"])
    sheet.append(["2026-06-01 23:00:00-23:05:00", "Spraying", "Someone"])
    buf = io.BytesIO()
    wb.save(buf)

    xlsx_upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_a_id},
        files=_upload_files(
            "flight_record.xlsx", buf.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ),
        headers=headers,
    )
    xlsx_source_file_id = xlsx_upload.json()["source_file_id"]
    await _run_flight_parse(uuid.UUID(xlsx_upload.json()["processing_run"]["id"]), member["org_id"])

    attach = await api_client.post(
        f"/api/v1/flights/source-files/{xlsx_source_file_id}/rows/0/attach",
        json={"flight_id": other_job_flight_id},
        headers=headers,
    )
    assert attach.status_code == 400


async def test_xlsx_duplicate_upload_to_same_job_is_rejected_unless_forced(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_xlsx_bytes: bytes
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers)
    files = _upload_files(
        "flight_record.xlsx", dji_sample_xlsx_bytes,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    first = await api_client.post(
        "/api/v1/flights/upload", data={"job_id": job_id}, files=files, headers=headers
    )
    assert first.status_code == 202

    second = await api_client.post(
        "/api/v1/flights/upload", data={"job_id": job_id}, files=files, headers=headers
    )
    assert second.status_code == 409
    assert second.json()["detail"]["existing_source_file_id"] == first.json()["source_file_id"]


async def test_organization_b_cannot_read_organization_as_flight(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    org_a = await make_org_member()
    org_b = await make_org_member()
    headers_a = {"Authorization": f"Bearer {mint_token(user_id=org_a['user_id'])}"}
    headers_b = {"Authorization": f"Bearer {mint_token(user_id=org_b['user_id'])}"}

    job_id = await _create_job(api_client, headers_a)
    upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files=_upload_files("mission.kml", dji_sample_kml_bytes, "application/vnd.google-earth.kml+xml"),
        headers=headers_a,
    )
    run_id = upload.json()["processing_run"]["id"]
    await _run_flight_parse(uuid.UUID(run_id), org_a["org_id"])

    sources = await api_client.get(f"/api/v1/jobs/{job_id}/flight-sources", headers=headers_a)
    flight_id = sources.json()[0]["flight_id"]

    response = await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers_b)
    assert response.status_code == 404
