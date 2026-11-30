"""Application records over HTTP (PROJECT_SPEC.md §13a;
docs/adr/0005-application-record.md): create (manual and prefilled from a
real processed flight), per-field provenance, PATCH history, voiding instead
of deleting, the customer copy, role gating and tenant isolation."""

import csv
import io
import json
import uuid

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.audit.models import AuditLogEntry
from app.config.settings import get_settings
from app.flights.normalization.models import FlightValueProvenance
from app.processing.tasks import _run_flight_parse
from app.users.models import OrganizationRole
from tests.integration.conftest import requires_database

pytestmark = requires_database

_COMPLETE_RECORD = {
    "product_name": "Example Fungicide",
    "authorisation_number": "12345 N",
    "application_date": "2026-06-01",
    "started_at": "2026-06-01T08:30:00+02:00",
    "dose_value": 1.5,
    "dose_unit": "L/ha",
    "parcel_reference": "NL-RVO-0001234",
    "area_treated_m2": 25000,
    "crop_name": "Winter wheat",
    "crop_eppo_code": "trzaw",
    "growth_stage_bbch": "31",
    "applicator_name": "J. de Vries",
    "equipment": "DJI Agras T50",
    "quantity_applied_value": 37.5,
    "quantity_applied_unit": "L",
}


async def _headers(make_org_member, mint_token, role: OrganizationRole = OrganizationRole.OWNER) -> tuple:
    member = await make_org_member(role=role)
    return member, {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}


async def _create_job(api_client: httpx.AsyncClient, headers: dict) -> str:
    response = await api_client.post("/api/v1/jobs", json={"reference": "Spray job"}, headers=headers)
    assert response.status_code == 201
    return response.json()["id"]


async def _audit_events(entity_id: str) -> list[str]:
    engine = create_async_engine(get_settings().migrations_database_url)
    try:
        async with async_sessionmaker(engine)() as session:
            rows = await session.execute(
                select(AuditLogEntry.event_type)
                .where(AuditLogEntry.entity_id == uuid.UUID(entity_id))
                .order_by(AuditLogEntry.created_at)
            )
            return list(rows.scalars().all())
    finally:
        await engine.dispose()


async def _provenance_rows(record_id: str, field_name: str) -> list[FlightValueProvenance]:
    engine = create_async_engine(get_settings().migrations_database_url)
    try:
        async with async_sessionmaker(engine)() as session:
            rows = await session.execute(
                select(FlightValueProvenance)
                .where(
                    FlightValueProvenance.application_record_id == uuid.UUID(record_id),
                    FlightValueProvenance.field_name == field_name,
                )
                .order_by(FlightValueProvenance.created_at)
            )
            return list(rows.scalars().all())
    finally:
        await engine.dispose()


async def test_create_manual_record_reports_missing_fields_and_user_entered_provenance(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _headers(make_org_member, mint_token)
    job_id = await _create_job(api_client, headers)

    response = await api_client.post(
        f"/api/v1/jobs/{job_id}/application-records",
        json={"product_name": "Example Fungicide", "crop_name": "Winter wheat"},
        headers=headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["type_of_use"] == "surface_area"
    assert body["product_name"] == "Example Fungicide"
    assert body["voided_at"] is None
    assert set(body["missing_fields"]) == {
        "authorisation_number", "application_date", "dose_value", "dose_unit",
        "parcel_reference", "area_treated_m2",
    }
    assert set(body["check_label_fields"]) == {"started_at", "growth_stage_bbch"}
    assert set(body["provenance"]) == {"product_name", "crop_name"}
    assert body["provenance"]["product_name"]["derivation_type"] == "user_entered"
    assert body["provenance"]["product_name"]["source_format"] == "user_input"
    assert body["prefill_notes"] == []

    assert await _audit_events(body["id"]) == ["application_record.created"]


async def test_complete_record_has_no_missing_fields_and_normalises_codes(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _headers(make_org_member, mint_token)
    job_id = await _create_job(api_client, headers)

    response = await api_client.post(
        f"/api/v1/jobs/{job_id}/application-records", json=_COMPLETE_RECORD, headers=headers
    )
    assert response.status_code == 201
    body = response.json()
    assert body["missing_fields"] == []
    assert body["check_label_fields"] == []
    assert body["crop_eppo_code"] == "TRZAW"
    assert body["area_treated_m2"] == 25000.0
    assert body["provenance"]["area_treated_m2"]["normalized_unit"] == "m2"
    assert body["provenance"]["dose_value"]["normalized_unit"] == "L/ha"


async def test_prefill_from_a_processed_flight(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    member, headers = await _headers(make_org_member, mint_token)
    job_id = await _create_job(api_client, headers)
    upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files={"file": ("mission.kml", dji_sample_kml_bytes, "application/vnd.google-earth.kml+xml")},
        headers=headers,
    )
    assert upload.status_code == 202
    await _run_flight_parse(uuid.UUID(upload.json()["processing_run"]["id"]), member["org_id"])
    [flight] = (await api_client.get(f"/api/v1/jobs/{job_id}/flights", headers=headers)).json()
    flight_detail = (await api_client.get(f"/api/v1/flights/{flight['id']}", headers=headers)).json()

    response = await api_client.post(
        f"/api/v1/jobs/{job_id}/application-records",
        json={"prefill_from_flights": True, "authorisation_number": "12345 N"},
        headers=headers,
    )
    assert response.status_code == 201
    body = response.json()

    # Values the flight carries are proposed, with the flight as their origin.
    assert body["started_at"] is not None
    assert body["application_date"] is not None
    started = body["provenance"]["started_at"]
    assert started["source_format"] == flight_detail["source_format"]
    assert started["source_field"] == f"flight:{flight['id']}.started_at"
    assert body["provenance"]["application_date"]["derivation_type"] == "calculated"
    if flight_detail["covered_area_m2"] is not None:
        assert body["area_treated_m2"] == flight_detail["covered_area_m2"]
        assert body["provenance"]["area_treated_m2"]["normalized_unit"] == "m2"
    assert body["equipment"] is not None and body["equipment"].startswith("DJI")

    # The operator's explicit value wins and is recorded as entered.
    assert body["authorisation_number"] == "12345 N"
    assert body["provenance"]["authorisation_number"]["derivation_type"] == "user_entered"

    # Fields a drone export never carries stay empty.
    for field_name in ("parcel_reference", "crop_name", "growth_stage_bbch"):
        assert body[field_name] is None
    assert "parcel_reference" in body["missing_fields"]


async def test_prefill_without_flights_explains_why_nothing_was_filled(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _headers(make_org_member, mint_token)
    job_id = await _create_job(api_client, headers)
    response = await api_client.post(
        f"/api/v1/jobs/{job_id}/application-records", json={"prefill_from_flights": True}, headers=headers
    )
    assert response.status_code == 201
    assert response.json()["prefill_notes"] == ["This job has no application flights to take values from"]


async def test_patch_appends_provenance_and_ignores_unchanged_values(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _headers(make_org_member, mint_token)
    job_id = await _create_job(api_client, headers)
    created = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/application-records", json=_COMPLETE_RECORD, headers=headers
        )
    ).json()
    record_id = created["id"]

    # Re-sending the same numeric value (1.5 vs stored 1.5000) is not a change.
    unchanged = await api_client.patch(
        f"/api/v1/application-records/{record_id}", json={"dose_value": 1.5}, headers=headers
    )
    assert unchanged.status_code == 200
    assert await _audit_events(record_id) == ["application_record.created"]

    changed = await api_client.patch(
        f"/api/v1/application-records/{record_id}",
        json={"dose_value": 2.0, "parcel_reference": None},
        headers=headers,
    )
    assert changed.status_code == 200
    body = changed.json()
    assert body["dose_value"] == 2.0
    assert body["parcel_reference"] is None
    assert "parcel_reference" in body["missing_fields"]
    assert "parcel_reference" not in body["provenance"]

    history = await _provenance_rows(record_id, "dose_value")
    assert [row.normalized_value for row in history] == ["1.5", "2.0"]
    assert await _audit_events(record_id) == ["application_record.created", "application_record.updated"]


async def test_void_keeps_the_record_and_blocks_changes(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _headers(make_org_member, mint_token)
    job_id = await _create_job(api_client, headers)
    record_id = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/application-records", json=_COMPLETE_RECORD, headers=headers
        )
    ).json()["id"]

    voided = await api_client.post(
        f"/api/v1/application-records/{record_id}/void", json={"reason": "Entered twice"}, headers=headers
    )
    assert voided.status_code == 200
    assert voided.json()["voided_at"] is not None
    assert voided.json()["void_reason"] == "Entered twice"

    assert (
        await api_client.post(
            f"/api/v1/application-records/{record_id}/void", json={"reason": "Again"}, headers=headers
        )
    ).status_code == 409
    assert (
        await api_client.patch(
            f"/api/v1/application-records/{record_id}", json={"crop_name": "Barley"}, headers=headers
        )
    ).status_code == 409
    deleted = await api_client.delete(f"/api/v1/application-records/{record_id}", headers=headers)
    assert deleted.status_code == 405

    listed = (await api_client.get(f"/api/v1/jobs/{job_id}/application-records", headers=headers)).json()
    assert [r["id"] for r in listed] == [record_id]
    active = (
        await api_client.get(
            f"/api/v1/jobs/{job_id}/application-records?include_voided=false", headers=headers
        )
    ).json()
    assert active == []
    assert await _audit_events(record_id) == ["application_record.created", "application_record.voided"]


async def test_customer_copy_leaves_out_voided_records_and_the_applicator(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _headers(make_org_member, mint_token)
    job_id = await _create_job(api_client, headers)
    kept = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/application-records", json=_COMPLETE_RECORD, headers=headers
        )
    ).json()
    dropped = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/application-records", json={"product_name": "Mistake"}, headers=headers
        )
    ).json()
    await api_client.post(
        f"/api/v1/application-records/{dropped['id']}/void", json={"reason": "Wrong job"}, headers=headers
    )

    response = await api_client.get(f"/api/v1/jobs/{job_id}/application-records/export", headers=headers)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert "attachment" in response.headers["content-disposition"]
    payload = json.loads(response.text)
    assert payload["job_reference"] == "Spray job"
    [record] = payload["records"]
    assert record["record_id"] == kept["id"]
    fields = record["fields"]
    assert fields["area_treated_ha"] == {"value": 2.5, "origin": "entered_by_operator"}
    assert fields["authorisation_number"]["value"] == "12345 N"
    assert record["start_time_local"] == "08:30"
    assert "applicator_name" not in fields
    assert "J. de Vries" not in response.text
    assert "compliance" in payload["note"]

    csv_response = await api_client.get(
        f"/api/v1/jobs/{job_id}/application-records/export?format=csv", headers=headers
    )
    assert csv_response.status_code == 200
    assert csv_response.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(csv_response.text)))
    assert len(rows) == 1
    assert rows[0]["area_treated_ha"] == "2.5000"
    assert rows[0]["product_name_origin"] == "entered_by_operator"
    assert "applicator_name" not in rows[0]
    assert "J. de Vries" not in csv_response.text

    assert await _audit_events(job_id) == [
        "job.created", "application_records.exported", "application_records.exported",
    ]


async def test_csv_copy_neutralises_spreadsheet_formulas(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _headers(make_org_member, mint_token)
    job_id = await _create_job(api_client, headers)
    await api_client.post(
        f"/api/v1/jobs/{job_id}/application-records",
        json={"product_name": '=HYPERLINK("http://example.com","Click")', "equipment": "@SUM(1+1)"},
        headers=headers,
    )
    response = await api_client.get(
        f"/api/v1/jobs/{job_id}/application-records/export?format=csv", headers=headers
    )
    [row] = list(csv.DictReader(io.StringIO(response.text)))
    assert row["product_name"].startswith("'=")
    assert row["equipment"] == "'@SUM(1+1)"


async def test_unsupported_use_type_and_invalid_codes_are_rejected(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _headers(make_org_member, mint_token)
    job_id = await _create_job(api_client, headers)
    url = f"/api/v1/jobs/{job_id}/application-records"

    seed = await api_client.post(url, json={"type_of_use": "seed_treatment"}, headers=headers)
    assert seed.status_code == 422
    assert "surface areas" in seed.json()["detail"]

    for bad in (
        {"growth_stage_bbch": "flowering"},
        {"crop_eppo_code": "wheat!"},
        {"started_at": "2026-06-01T08:30:00"},  # no time zone
        {"dose_value": -1},
        {"dose_unit": "L/mu"},
    ):
        assert (await api_client.post(url, json=bad, headers=headers)).status_code == 422, bad

    ranged = await api_client.post(url, json={"growth_stage_bbch": "61-65"}, headers=headers)
    assert ranged.status_code == 201


async def test_read_only_customer_role_is_denied(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, owner_headers = await _headers(make_org_member, mint_token)
    _, customer_headers = await _headers(
        make_org_member, mint_token, role=OrganizationRole.READ_ONLY_CUSTOMER
    )
    job_id = await _create_job(api_client, owner_headers)

    response = await api_client.get(f"/api/v1/jobs/{job_id}/application-records", headers=customer_headers)
    assert response.status_code == 403
    response = await api_client.post(
        f"/api/v1/jobs/{job_id}/application-records", json={}, headers=customer_headers
    )
    assert response.status_code == 403


async def test_records_are_isolated_per_organization(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers_a = await _headers(make_org_member, mint_token)
    _, headers_b = await _headers(make_org_member, mint_token)
    job_id = await _create_job(api_client, headers_a)
    record_id = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/application-records", json=_COMPLETE_RECORD, headers=headers_a
        )
    ).json()["id"]

    other = await api_client.get(f"/api/v1/application-records/{record_id}", headers=headers_b)
    assert other.status_code == 404
    assert (
        await api_client.patch(
            f"/api/v1/application-records/{record_id}", json={"crop_name": "X"}, headers=headers_b
        )
    ).status_code == 404
    assert (
        await api_client.post(
            f"/api/v1/application-records/{record_id}/void", json={"reason": "Not mine"}, headers=headers_b
        )
    ).status_code == 404
    assert (
        await api_client.get(f"/api/v1/jobs/{job_id}/application-records", headers=headers_b)
    ).status_code == 404
    assert (
        await api_client.get(f"/api/v1/jobs/{job_id}/application-records/export", headers=headers_b)
    ).status_code == 404
    assert (
        await api_client.post(f"/api/v1/jobs/{job_id}/application-records", json={}, headers=headers_b)
    ).status_code == 404

    # Org A still sees its own record unchanged.
    own = await api_client.get(f"/api/v1/application-records/{record_id}", headers=headers_a)
    assert own.status_code == 200
    assert own.json()["crop_name"] == "Winter wheat"
