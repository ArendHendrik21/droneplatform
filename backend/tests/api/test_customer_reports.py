"""Customer reports (PROJECT_SPEC.md §15; docs/adr/0007-customer-report.md):
versioned, frozen, generated from the same stored data as the job page,
missing data shown as missing, and left-out sections stated."""

import hashlib
import io
import json
import sys
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from pypdf import PdfReader
from shapely.geometry import mapping
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.audit.models import AuditLogEntry
from app.config.settings import get_settings
from app.processing.tasks import _run_flight_parse
from app.reports import i18n
from app.reports.models import CustomerReport
from app.reports.tasks import _run_report_generate
from app.users.models import OrganizationRole
from tests.integration.conftest import requires_database

pytestmark = requires_database

_SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
sys.path.insert(0, str(_SCRIPTS))
import synthetic_flights as sf  # noqa: E402

PARCEL_FILE = _SCRIPTS.parent.parent / "fixtures" / "synthetic" / "illustratief_perceel_dronten.geojson"

_RECORD = {
    "product_name": "Voorbeeldmiddel",
    "dose_value": 1.5,
    "dose_unit": "L/ha",
    "applicator_name": "J. de Vries",
}


async def _member(make_org_member, mint_token, role: OrganizationRole = OrganizationRole.OWNER):
    member = await make_org_member(role=role)
    return member, {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}


async def _job_with_flights(api_client: httpx.AsyncClient, headers: dict, member: dict) -> str:
    parcel, _ = sf.parcels_from_geojson(json.loads(PARCEL_FILE.read_text(encoding="utf-8")))[0]
    customer_id = (
        await api_client.post("/api/v1/customers", json={"name": "Maatschap Jansen"}, headers=headers)
    ).json()["id"]
    property_id = (
        await api_client.post("/api/v1/properties", json={"name": "Kavel Dronten"}, headers=headers)
    ).json()["id"]
    await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/import",
        json={"geometry": mapping(parcel)},
        headers=headers,
    )
    job_id = (
        await api_client.post(
            "/api/v1/jobs",
            json={
                "reference": "2026-041",
                "property_id": property_id,
                "customer_id": customer_id,
                "service_requested": "Bladbemesting",
            },
            headers=headers,
        )
    ).json()["id"]
    plan = sf.SprayPlan()
    start = datetime(2026, 5, 12, 8, 30, tzinfo=ZoneInfo("Europe/Amsterdam"))
    job = sf.plan_job(parcel, plan=plan, start=start)
    for flight in job.flights[:3]:
        record_id = f"R{9_200_000_000 + flight.index}"
        name = sf.dji_agms_filename(flight, record_id, filename_tz="Asia/Shanghai")
        upload = await api_client.post(
            "/api/v1/flights/upload",
            data={"job_id": job_id},
            files={"file": (name, sf.dji_agms_kml(flight, plan, record_id=record_id), "application/xml")},
            headers=headers,
        )
        assert upload.status_code == 202, upload.text
        await _run_flight_parse(uuid.UUID(upload.json()["processing_run"]["id"]), member["org_id"])
    return job_id


async def _generate(api_client: httpx.AsyncClient, headers: dict, member: dict, job_id: str, **body) -> dict:
    created = await api_client.post(f"/api/v1/jobs/{job_id}/reports", json=body, headers=headers)
    assert created.status_code == 202, created.text
    assert created.json()["status"] == "generating"
    await _run_report_generate(uuid.UUID(created.json()["id"]), member["org_id"])
    detail = await api_client.get(f"/api/v1/reports/{created.json()['id']}", headers=headers)
    assert detail.status_code == 200
    return detail.json()


def _pdf_text(content: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(content)).pages)


async def test_report_matches_the_job_page_and_downloads_as_pdf(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = await _job_with_flights(api_client, headers, member)
    await api_client.post(f"/api/v1/jobs/{job_id}/application-records", json=_RECORD, headers=headers)

    report = await _generate(
        api_client, headers, member, job_id, operator_note="Slootkant bewust overgeslagen."
    )
    assert report["status"] == "ready"
    assert report["version"] == 1
    snapshot = report["snapshot"]

    # Same figures as the internal job page - the report may never contradict it.
    coverage = (await api_client.get(f"/api/v1/jobs/{job_id}/parcel-coverage", headers=headers)).json()
    section = snapshot["sections"]["coverage"]
    assert section["covered_m2"] == pytest.approx(coverage["covered_m2"])
    assert section["coverage_percentage"] == pytest.approx(coverage["coverage_percentage"])
    assert section["uncovered_m2"] == pytest.approx(coverage["uncovered_m2"])
    flights = (await api_client.get(f"/api/v1/jobs/{job_id}/flights", headers=headers)).json()
    assert {f["flight_id"] for f in snapshot["sections"]["flights"]["items"]} == {f["id"] for f in flights}
    assert snapshot["job"]["customer_name"] == "Maatschap Jansen"
    assert snapshot["job"]["first_flight_date"] == "2026-05-12"

    # The treatment record is the Article 4 customer copy: no applicator name.
    rows = snapshot["sections"]["application"]["records"][0]["rows"]
    assert {r["field"] for r in rows}.isdisjoint({"applicator_name"})
    assert "J. de Vries" not in json.dumps(snapshot)
    product = next(r for r in rows if r["field"] == "product_name")
    assert product["origin_label"] == "Ingevoerd door uitvoerder"
    # Fields left empty are listed as limitations, never filled in.
    quality_codes = [i["code"] for i in snapshot["sections"]["data_quality"]["items"]]
    assert "application_record_incomplete" in quality_codes
    # One line per kind of warning, not one per flight; warnings about the
    # drone's own field boundary are not the customer's concern.
    assert quality_codes.count("start_time_from_filename_timezone_unverified") == 1
    filename_line = next(
        i for i in snapshot["sections"]["data_quality"]["items"]
        if i["code"] == "start_time_from_filename_timezone_unverified"
    )
    assert filename_line["text"].startswith("Alle vluchten:")
    assert "coverage_percentage_unavailable" not in quality_codes

    download = await api_client.get(f"/api/v1/reports/{report['id']}/pdf", headers=headers)
    assert download.status_code == 200
    assert download.headers["content-type"] == "application/pdf"
    assert 'filename="behandelrapport-2026-041-v1.pdf"' in download.headers["content-disposition"]
    assert hashlib.sha256(download.content).hexdigest() == report["pdf_sha256"]
    pdf_text = _pdf_text(download.content)
    assert "Maatschap Jansen" in pdf_text
    assert "Slootkant bewust overgeslagen." in pdf_text
    assert "J. de Vries" not in pdf_text

    engine = create_async_engine(get_settings().migrations_database_url)
    try:
        async with async_sessionmaker(engine)() as session:
            events = (
                await session.execute(
                    select(AuditLogEntry.event_type).where(AuditLogEntry.entity_id == uuid.UUID(report["id"]))
                )
            ).scalars().all()
    finally:
        await engine.dispose()
    assert {"customer_report.requested", "customer_report.generated", "customer_report.downloaded"} <= set(
        events
    )


async def test_a_new_version_leaves_the_old_one_unchanged(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = await _job_with_flights(api_client, headers, member)
    first = await _generate(api_client, headers, member, job_id)

    await api_client.patch(
        f"/api/v1/jobs/{job_id}", json={"service_requested": "Gewasbescherming"}, headers=headers
    )
    second = await _generate(api_client, headers, member, job_id)

    assert second["version"] == 2
    assert second["snapshot"]["job"]["service_requested"] == "Gewasbescherming"
    again = (await api_client.get(f"/api/v1/reports/{first['id']}", headers=headers)).json()
    assert again["snapshot"] == first["snapshot"]
    assert again["pdf_sha256"] == first["pdf_sha256"]

    listed = (await api_client.get(f"/api/v1/jobs/{job_id}/reports", headers=headers)).json()
    assert [r["version"] for r in listed] == [2, 1]

    # Frozen in the database too, not only by the absence of an API route.
    engine = create_async_engine(get_settings().database_url)
    try:
        async with async_sessionmaker(engine)() as session:
            with pytest.raises(DBAPIError, match="frozen"):
                async with session.begin():
                    await session.execute(
                        text("SELECT set_config('app.current_org_id', :org, true)"),
                        {"org": str(member["org_id"])},
                    )
                    await session.execute(
                        update(CustomerReport)
                        .where(CustomerReport.id == uuid.UUID(first["id"]))
                        .values(operator_note="rewritten")
                    )
    finally:
        await engine.dispose()
    assert (await api_client.delete(f"/api/v1/reports/{first['id']}", headers=headers)).status_code == 405


async def test_left_out_sections_are_stated_and_reasons_stay_internal(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = await _job_with_flights(api_client, headers, member)
    report = await _generate(
        api_client,
        headers,
        member,
        job_id,
        excluded_sections=[{"section": "coverage", "reason": "Klant wil alleen de registratie"}],
    )
    snapshot = report["snapshot"]
    assert snapshot["sections"]["coverage"] == {"included": False}
    assert snapshot["excluded_sections"] == [{"section": "coverage", "title": "Dekking"}]
    assert "Klant wil alleen" not in json.dumps(snapshot)
    assert report["excluded_sections"][0]["reason"] == "Klant wil alleen de registratie"

    pdf = (await api_client.get(f"/api/v1/reports/{report['id']}/pdf", headers=headers)).content
    text_ = _pdf_text(pdf)
    assert "niet in dit rapport opgenomen: Dekking" in text_
    assert "Klant wil alleen" not in text_


async def test_a_job_without_parcel_or_flights_says_what_is_missing(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = (await api_client.post("/api/v1/jobs", json={"reference": "Leeg"}, headers=headers)).json()["id"]
    report = await _generate(api_client, headers, member, job_id)
    snapshot = report["snapshot"]
    assert snapshot["sections"]["coverage"]["status"] == "no_property"
    assert "covered_m2" not in snapshot["sections"]["coverage"]
    assert snapshot["sections"]["flights"]["totals"]["total_duration_seconds"] is None
    codes = [i["code"] for i in snapshot["sections"]["data_quality"]["items"]]
    assert {"no_flights", "coverage_no_property"} <= set(codes)


async def test_validation_and_access(api_client: httpx.AsyncClient, mint_token, make_org_member) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = (await api_client.post("/api/v1/jobs", json={"reference": "X"}, headers=headers)).json()["id"]

    duplicate = await api_client.post(
        f"/api/v1/jobs/{job_id}/reports",
        json={"excluded_sections": [{"section": "coverage"}, {"section": "coverage"}]},
        headers=headers,
    )
    assert duplicate.status_code == 422
    unknown = await api_client.post(
        f"/api/v1/jobs/{job_id}/reports", json={"excluded_sections": [{"section": "job"}]}, headers=headers
    )
    assert unknown.status_code == 422

    created = await api_client.post(f"/api/v1/jobs/{job_id}/reports", json={}, headers=headers)
    not_ready = await api_client.get(f"/api/v1/reports/{created.json()['id']}/pdf", headers=headers)
    assert not_ready.status_code == 409

    _, other_headers = await _member(make_org_member, mint_token)
    other = await api_client.get(f"/api/v1/reports/{created.json()['id']}", headers=other_headers)
    assert other.status_code == 404
    assert (
        await api_client.post(f"/api/v1/jobs/{job_id}/reports", json={}, headers=other_headers)
    ).status_code == 404

    _, customer_headers = await _member(make_org_member, mint_token, role=OrganizationRole.READ_ONLY_CUSTOMER)
    assert (
        await api_client.get(f"/api/v1/jobs/{job_id}/reports", headers=customer_headers)
    ).status_code == 403


async def test_report_language_follows_the_customer_unless_chosen(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = await _job_with_flights(api_client, headers, member)
    job = (await api_client.get(f"/api/v1/jobs/{job_id}", headers=headers)).json()
    patched = await api_client.patch(
        f"/api/v1/customers/{job['customer_id']}", json={"report_language": "it"}, headers=headers
    )
    assert patched.status_code == 200 and patched.json()["report_language"] == "it"
    assert (
        await api_client.patch(
            f"/api/v1/customers/{job['customer_id']}", json={"report_language": "fr"}, headers=headers
        )
    ).status_code == 422

    italian = (await api_client.post(f"/api/v1/jobs/{job_id}/reports", json={}, headers=headers)).json()
    assert italian["language"] == "it"
    await _run_report_generate(uuid.UUID(italian["id"]), member["org_id"])
    detail = (await api_client.get(f"/api/v1/reports/{italian['id']}", headers=headers)).json()
    assert detail["snapshot"]["language"] == "it"
    assert detail["snapshot"]["sections"]["flights"]["items"][0]["flight_type_label"] == "Applicazione"
    pdf = (await api_client.get(f"/api/v1/reports/{italian['id']}/pdf", headers=headers)).content
    text_ = _pdf_text(pdf)
    assert "Rapporto di trattamento" in text_ and "Committente" in text_

    german = (
        await api_client.post(f"/api/v1/jobs/{job_id}/reports", json={"language": "de"}, headers=headers)
    ).json()
    assert german["language"] == "de" and german["version"] == 2
    await _run_report_generate(uuid.UUID(german["id"]), member["org_id"])
    pdf = (await api_client.get(f"/api/v1/reports/{german['id']}/pdf", headers=headers)).content
    assert "Behandlungsbericht" in _pdf_text(pdf)


async def test_texts_endpoint_gives_the_catalog_in_one_language(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _member(make_org_member, mint_token)
    italian = (await api_client.get("/api/v1/report-texts/it", headers=headers)).json()
    assert italian["Dekking"] == "Copertura" and len(italian) == len(i18n.CATALOG)
    assert (await api_client.get("/api/v1/report-texts/nl", headers=headers)).json() == {}
    assert (await api_client.get("/api/v1/report-texts/fr", headers=headers)).status_code == 404
