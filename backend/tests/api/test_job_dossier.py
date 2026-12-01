"""One list of a job's files and the job dossier ZIP (docs/adr/0018-job-dossier.md)."""

import hashlib
import io
import json
import uuid
import zipfile

import httpx
from sqlalchemy import select

from app.documents.models import Document
from app.reports.tasks import _run_report_generate
from app.shared.db import tenant_session
from app.shared.storage import StorageService
from tests.api.test_commercial import _member
from tests.api.test_customer_reports import _job_with_flights
from tests.api.test_documents import PDF, PDF_V2, _upload
from tests.api.test_observation_photos import jpeg
from tests.api.test_observations import _body
from tests.integration.conftest import requires_database

pytestmark = requires_database


async def _dossier_job(api_client: httpx.AsyncClient, headers: dict, member: dict) -> str:
    job_id = await _job_with_flights(api_client, headers, member)
    job = (await api_client.get(f"/api/v1/jobs/{job_id}", headers=headers)).json()
    await api_client.post(
        "/api/v1/documents", headers=headers, **_upload(kind="notification", title="SCIA", job_id=job_id)
    )
    await api_client.post(
        "/api/v1/documents",
        headers=headers,
        **_upload(
            kind="other", title="Contract", customer_id=job["customer_id"], content=PDF_V2, filename="c.pdf"
        ),
    )
    # Valid on the flight days (12 May 2026) and one that ended before.
    await api_client.post(
        "/api/v1/documents",
        headers=headers,
        **_upload(kind="insurance", title="Polis 2026", valid_until="2026-12-31"),
    )
    await api_client.post(
        "/api/v1/documents",
        headers=headers,
        **_upload(kind="insurance", title="Polis 2025", valid_until="2025-12-31"),
    )
    observation = (
        await api_client.post(
            "/api/v1/observations", json=_body(job["property_id"], job_id=job_id), headers=headers
        )
    ).json()
    await api_client.post(
        f"/api/v1/observations/{observation['id']}/photos",
        files={"file": ("IMG_1.JPG", jpeg(), "image/jpeg")},
        headers=headers,
    )
    report = (await api_client.post(f"/api/v1/jobs/{job_id}/reports", json={}, headers=headers)).json()
    await _run_report_generate(uuid.UUID(report["id"]), member["org_id"])
    return job_id


async def test_files_list_holds_every_stored_file_of_the_job(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = await _dossier_job(api_client, headers, member)

    files = (await api_client.get(f"/api/v1/jobs/{job_id}/files", headers=headers)).json()
    kinds = [f["kind"] for f in files]
    assert kinds.count("flight_source") == 3
    assert {f["label"] for f in files if f["kind"] == "document"} == {"SCIA", "Contract", "Polis 2026"}
    assert kinds.count("observation_photo") == 1 and kinds.count("report") == 1
    assert all("storage_key" not in f for f in files)

    source = next(f for f in files if f["kind"] == "flight_source")
    assert source["href"] == f"/api/flight-source-files/{source['id']}/file"
    download = await api_client.get(f"/api/v1/flight-source-files/{source['id']}/file", headers=headers)
    assert download.status_code == 200
    assert hashlib.sha256(download.content).hexdigest() == source["sha256"]
    assert download.headers["x-content-sha256"] == source["sha256"]

    other, other_headers = await _member(make_org_member, mint_token)
    assert (await api_client.get(f"/api/v1/jobs/{job_id}/files", headers=other_headers)).status_code == 404
    assert (
        await api_client.get(f"/api/v1/flight-source-files/{source['id']}/file", headers=other_headers)
    ).status_code == 404


async def test_dossier_zip_has_files_data_and_manifest_and_names_what_it_left_out(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = await _dossier_job(api_client, headers, member)

    # Damage one stored file: the dossier must not carry it as if it were the original.
    async with tenant_session(member["org_id"]) as session:
        contract = (await session.execute(select(Document).where(Document.title == "Contract"))).scalar_one()
        StorageService().upload(
            key=contract.storage_key, fileobj=io.BytesIO(PDF), content_type="application/pdf"
        )

    response = await api_client.get(f"/api/v1/jobs/{job_id}/dossier.zip", headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert 'filename="dossier-2026-041-' in response.headers["content-disposition"]

    archive = zipfile.ZipFile(io.BytesIO(response.content))
    names = set(archive.namelist())
    manifest = json.loads(archive.read("manifest.json"))
    assert manifest["job"]["reference"] == "2026-041" and "README.txt" in names

    included = [f for f in manifest["files"] if f["included"]]
    for entry in included:
        assert hashlib.sha256(archive.read(entry["path"])).hexdigest() == entry["sha256"]
    [left_out] = [f for f in manifest["files"] if not f["included"]]
    assert left_out["label"] == "Contract" and "checksum" in left_out["reason"]
    assert left_out["path"] not in names
    assert {f["kind"] for f in included} == {"flight_source", "document", "observation_photo", "report"}

    flights = json.loads(archive.read("data/flights.json"))
    assert len(flights) == 3 and all("storage_key" not in f for f in flights)
    boundaries = json.loads(archive.read("data/property_boundaries.json"))
    assert boundaries[0]["geometry"]["type"] == "MultiPolygon"
    observations = json.loads(archive.read("data/observations.json"))
    assert observations[0]["geometry"]["type"] == "Point"
    assert "flight_track_points" in manifest["data_tables"]
    audit = json.loads(archive.read("data/audit_log.json"))
    assert any(e["event_type"] == "document.uploaded" for e in audit)
    assert "application-records/application-records.csv" in names
    assert all(
        "storage_key" not in json.dumps(json.loads(archive.read(n))) for n in names if n.startswith("data/")
    )

    events = json.loads(
        archive.read("data/audit_log.json")
    )  # the export itself is audited after the archive is built
    assert not any(e["event_type"] == "job.dossier_exported" for e in events)
    again = zipfile.ZipFile(
        io.BytesIO((await api_client.get(f"/api/v1/jobs/{job_id}/dossier.zip", headers=headers)).content)
    )
    assert any(
        e["event_type"] == "job.dossier_exported" for e in json.loads(again.read("data/audit_log.json"))
    )
