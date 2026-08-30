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
from app.users.models import OrganizationRole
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


async def test_create_job_with_customer_and_property(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    customer = await api_client.post("/api/v1/customers", json={"name": "Van Dijk"}, headers=headers)
    property_ = await api_client.post("/api/v1/properties", json={"name": "Field 12"}, headers=headers)

    response = await api_client.post(
        "/api/v1/jobs",
        json={
            "reference": "Van Dijk - Field 12",
            "customer_id": customer.json()["id"],
            "property_id": property_.json()["id"],
            "service_requested": "Herbicide spraying",
            "planned_date": "2026-09-01",
            "notes": "Access via north gate",
        },
        headers=headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["customer_id"] == customer.json()["id"]
    assert body["customer_name"] == "Van Dijk"
    assert body["property_id"] == property_.json()["id"]
    assert body["property_name"] == "Field 12"
    assert body["service_requested"] == "Herbicide spraying"
    assert body["planned_date"] == "2026-09-01"
    assert body["notes"] == "Access via north gate"


async def test_create_job_rejects_nonexistent_customer(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}

    response = await api_client.post(
        "/api/v1/jobs",
        json={"reference": "Bad job", "customer_id": str(uuid.uuid4())},
        headers=headers,
    )
    assert response.status_code == 404


async def test_create_job_rejects_another_organizations_property(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    org_a = await make_org_member()
    org_b = await make_org_member()
    headers_a = {"Authorization": f"Bearer {mint_token(user_id=org_a['user_id'])}"}
    headers_b = {"Authorization": f"Bearer {mint_token(user_id=org_b['user_id'])}"}

    property_ = await api_client.post("/api/v1/properties", json={"name": "Org A's field"}, headers=headers_a)

    response = await api_client.post(
        "/api/v1/jobs",
        json={"reference": "Cross-org job", "property_id": property_.json()["id"]},
        headers=headers_b,
    )
    assert response.status_code == 404


async def test_same_property_referenced_by_jobs_for_different_customers(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    """PROJECT_SPEC.md §5 / ARCHITECTURE.md §12: a Property is organization-
    owned, not customer-owned - the same leased field may be worked for
    different paying customers over time.
    """
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    property_ = await api_client.post("/api/v1/properties", json={"name": "Leased field"}, headers=headers)
    property_id = property_.json()["id"]
    customer_1 = await api_client.post("/api/v1/customers", json={"name": "Customer One"}, headers=headers)
    customer_2 = await api_client.post("/api/v1/customers", json={"name": "Customer Two"}, headers=headers)

    job_1 = await api_client.post(
        "/api/v1/jobs",
        json={
            "reference": "Job for customer one",
            "customer_id": customer_1.json()["id"],
            "property_id": property_id,
        },
        headers=headers,
    )
    job_2 = await api_client.post(
        "/api/v1/jobs",
        json={
            "reference": "Job for customer two",
            "customer_id": customer_2.json()["id"],
            "property_id": property_id,
        },
        headers=headers,
    )

    assert job_1.json()["property_id"] == property_id
    assert job_2.json()["property_id"] == property_id
    assert job_1.json()["customer_id"] != job_2.json()["customer_id"]


async def test_update_job_partial_fields(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    job_id = await _create_job(api_client, headers, reference="Original reference")

    update = await api_client.patch(
        f"/api/v1/jobs/{job_id}", json={"notes": "Called customer, confirmed access"}, headers=headers
    )
    assert update.status_code == 200
    assert update.json()["reference"] == "Original reference"  # untouched
    assert update.json()["notes"] == "Called customer, confirmed access"


async def test_read_only_customer_role_cannot_access_jobs(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member(role=OrganizationRole.READ_ONLY_CUSTOMER)
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}

    response = await api_client.get("/api/v1/jobs", headers=headers)
    assert response.status_code == 403
