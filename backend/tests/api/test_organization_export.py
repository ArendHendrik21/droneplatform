"""Export of the whole organization (docs/adr/0019-organization-export.md)."""

import hashlib
import io
import json
import uuid
import zipfile

import httpx

from app.dossier.tasks import _run_organization_export
from app.users.models import OrganizationRole
from tests.api.test_customer_reports import _member
from tests.api.test_documents import _upload
from tests.api.test_job_dossier import _dossier_job
from tests.api.test_observations import _body, _property
from tests.integration.conftest import requires_database

pytestmark = requires_database


async def test_organization_export_holds_every_job_and_everything_around_them(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = await _dossier_job(api_client, headers, member)
    # Things not on a job: a property-level observation and a customer document.
    property_id = await _property(api_client, headers, name="Kavel zonder opdracht")
    await api_client.post("/api/v1/observations", json=_body(property_id), headers=headers)
    customer_id = (await api_client.get(f"/api/v1/jobs/{job_id}", headers=headers)).json()["customer_id"]
    await api_client.post(
        "/api/v1/documents",
        headers=headers,
        **_upload(kind="other", title="Raamovereenkomst", customer_id=customer_id),
    )

    requested = await api_client.post("/api/v1/organization/exports", headers=headers)
    assert requested.status_code == 202 and requested.json()["status"] == "pending"
    again = await api_client.post("/api/v1/organization/exports", headers=headers)
    assert again.status_code == 409

    export_id = requested.json()["id"]
    assert (
        await api_client.get(f"/api/v1/organization/exports/{export_id}/file", headers=headers)
    ).status_code == 409
    await _run_organization_export(uuid.UUID(export_id), member["org_id"])

    [listed] = (await api_client.get("/api/v1/organization/exports", headers=headers)).json()
    assert listed["status"] == "ready" and listed["summary"]["jobs"] == 1
    assert listed["summary"]["files_left_out"] == []

    download = await api_client.get(f"/api/v1/organization/exports/{export_id}/file", headers=headers)
    assert download.status_code == 200
    assert hashlib.sha256(download.content).hexdigest() == listed["sha256"]
    archive = zipfile.ZipFile(io.BytesIO(download.content))
    names = set(archive.namelist())
    manifest = json.loads(archive.read("manifest.json"))

    [job_part] = manifest["jobs"]
    folder = job_part["folder"]
    assert folder.startswith("jobs/2026-041-") and f"{folder}data/flights.json" in names
    assert f"{folder}application-records/application-records.csv" in names
    for entry in manifest["files"] + job_part["files"]:
        assert (
            entry["included"] and hashlib.sha256(archive.read(entry["path"])).hexdigest() == entry["sha256"]
        )

    observations = json.loads(archive.read("data/observations_not_on_a_job.json"))
    assert len(observations) == 1 and observations[0]["geometry"]["type"] == "Point"
    documents = json.loads(archive.read("data/documents_not_on_a_job.json"))
    assert "Raamovereenkomst" in {d["title"] for d in documents}
    assert any(
        e["event_type"] == "organization_export.requested"
        for e in json.loads(archive.read("data/audit_log.json"))
    )
    assert len(json.loads(archive.read("data/properties.json"))) == 2
    [membership] = json.loads(archive.read("data/organization_members.json"))
    assert membership["user_id"] == str(member["user_id"]) and membership["role"] == "owner"
    assert "README.txt" in names


async def test_only_owners_and_administrators_export_and_only_their_own(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, operator_headers = await _member(make_org_member, mint_token, role=OrganizationRole.OPERATOR)
    assert (
        await api_client.post("/api/v1/organization/exports", headers=operator_headers)
    ).status_code == 403
    assert (await api_client.get("/api/v1/organization/exports", headers=operator_headers)).status_code == 403

    member, headers = await _member(make_org_member, mint_token, role=OrganizationRole.ADMINISTRATOR)
    export_id = (await api_client.post("/api/v1/organization/exports", headers=headers)).json()["id"]
    await _run_organization_export(uuid.UUID(export_id), member["org_id"])
    _, other_headers = await _member(make_org_member, mint_token)
    assert (
        await api_client.get(f"/api/v1/organization/exports/{export_id}/file", headers=other_headers)
    ).status_code == 404
    assert (await api_client.get("/api/v1/organization/exports", headers=other_headers)).json() == []
