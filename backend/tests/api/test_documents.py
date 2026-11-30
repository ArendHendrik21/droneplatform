"""Documents through the API (PROJECT_SPEC.md §16; SECURITY.md §13;
docs/adr/0012-documents.md)."""

import hashlib
import uuid

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from tests.api.test_commercial import _member
from tests.api.test_customer_reports import _job_with_flights
from tests.integration.conftest import requires_database

pytestmark = requires_database

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PDF_V2 = b"%PDF-1.4\n% renewed\n%%EOF\n"


def _upload(**fields):
    content = fields.pop("content", PDF)
    name = fields.pop("filename", "vergunning.pdf")
    return {"files": {"file": (name, content, "application/pdf")}, "data": fields}


async def test_organization_document_versions_withdrawal_and_download(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _member(make_org_member, mint_token)
    created = await api_client.post(
        "/api/v1/documents",
        headers=headers,
        **_upload(
            kind="insurance",
            title="Aansprakelijkheid drones",
            reference=" POL-123 ",
            issued_by="Allianz",
            valid_from="2026-01-01",
            valid_until="2026-12-31",
        ),
    )
    assert created.status_code == 201, created.text
    first = created.json()
    assert first["scope"] == "organization" and first["reference"] == "POL-123"
    assert first["sha256_checksum"] == hashlib.sha256(PDF).hexdigest()
    assert first["mime_type"] == "application/pdf" and first["is_current"] is True

    download = await api_client.get(f"/api/v1/documents/{first['id']}/file", headers=headers)
    assert download.status_code == 200 and download.content == PDF
    assert download.headers["x-content-sha256"] == first["sha256_checksum"]

    # Descriptive fields can be corrected; the file cannot.
    patched = await api_client.patch(
        f"/api/v1/documents/{first['id']}", json={"title": "Aansprakelijkheid UAS"}, headers=headers
    )
    assert patched.json()["title"] == "Aansprakelijkheid UAS"
    bad_order = await api_client.patch(
        f"/api/v1/documents/{first['id']}", json={"valid_from": "2027-06-01"}, headers=headers
    )
    assert bad_order.status_code == 422

    # A renewal is a new version; the old one stays, superseded.
    renewed = await api_client.post(
        f"/api/v1/documents/{first['id']}/versions",
        headers=headers,
        files={"file": ("polis-2027.pdf", PDF_V2, "application/pdf")},
        data={"valid_from": "2027-01-01", "valid_until": "2027-12-31"},
    )
    assert renewed.status_code == 201, renewed.text
    second = renewed.json()
    assert second["supersedes_id"] == first["id"] and second["title"] == "Aansprakelijkheid UAS"
    assert second["reference"] == "POL-123" and second["valid_until"] == "2027-12-31"
    old = (await api_client.get(f"/api/v1/documents/{first['id']}", headers=headers)).json()
    assert old["superseded_by_id"] == second["id"] and old["is_current"] is False
    assert (
        await api_client.post(f"/api/v1/documents/{first['id']}/versions", headers=headers, **_upload())
    ).status_code == 409
    versions = (await api_client.get(f"/api/v1/documents/{first['id']}/versions", headers=headers)).json()
    assert [v["id"] for v in versions] == [second["id"], first["id"]]

    listed = (await api_client.get("/api/v1/documents?scope=organization", headers=headers)).json()
    assert [d["id"] for d in listed] == [second["id"]]
    history = (
        await api_client.get("/api/v1/documents?scope=organization&include_history=true", headers=headers)
    ).json()
    assert {d["id"] for d in history} == {first["id"], second["id"]}

    # Withdrawing needs a reason and keeps the row.
    assert (
        await api_client.post(
            f"/api/v1/documents/{second['id']}/withdraw", json={"reason": ""}, headers=headers
        )
    ).status_code == 422
    withdrawn = (
        await api_client.post(
            f"/api/v1/documents/{second['id']}/withdraw", json={"reason": "Polis opgezegd"}, headers=headers
        )
    ).json()
    assert withdrawn["withdrawn_reason"] == "Polis opgezegd" and withdrawn["is_current"] is False
    assert (await api_client.get("/api/v1/documents?scope=organization", headers=headers)).json() == []
    assert (
        await api_client.patch(f"/api/v1/documents/{second['id']}", json={"title": "x"}, headers=headers)
    ).status_code == 409

    # Another organization sees nothing.
    _, other = await _member(make_org_member, mint_token)
    assert (await api_client.get(f"/api/v1/documents/{first['id']}", headers=other)).status_code == 404
    assert (await api_client.get(f"/api/v1/documents/{first['id']}/file", headers=other)).status_code == 404


async def test_upload_is_checked_by_content_not_by_name(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _member(make_org_member, mint_token)
    fake = await api_client.post(
        "/api/v1/documents",
        headers=headers,
        **_upload(kind="other", title="x", content=b"MZ\x90\x00not a pdf"),
    )
    assert fake.status_code == 422 and "does not match" in fake.text
    exe = await api_client.post(
        "/api/v1/documents", headers=headers, **_upload(kind="other", title="x", filename="tool.exe")
    )
    assert exe.status_code == 422
    empty = await api_client.post(
        "/api/v1/documents", headers=headers, **_upload(kind="other", title="x", content=b"")
    )
    assert empty.status_code == 422
    traversal = await api_client.post(
        "/api/v1/documents",
        headers=headers,
        **_upload(kind="other", title="x", filename="../../etc/pass wd.pdf"),
    )
    assert traversal.status_code == 201 and traversal.json()["original_filename"] == "pass wd.pdf"


async def test_job_documents_carry_the_customer_and_expired_permits_show_at_completion(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    job_id = await _job_with_flights(api_client, headers, member)
    job = (await api_client.get(f"/api/v1/jobs/{job_id}", headers=headers)).json()

    scia = (
        await api_client.post(
            "/api/v1/documents", headers=headers, **_upload(kind="notification", title="SCIA", job_id=job_id)
        )
    ).json()
    assert scia["scope"] == "job" and scia["customer_id"] == job["customer_id"]
    wrong = await api_client.post(
        "/api/v1/documents",
        headers=headers,
        **_upload(kind="other", title="x", job_id=job_id, customer_id=str(uuid.uuid4())),
    )
    assert wrong.status_code == 422
    by_job = (await api_client.get(f"/api/v1/documents?job_id={job_id}", headers=headers)).json()
    by_customer = (
        await api_client.get(f"/api/v1/documents?customer_id={job['customer_id']}", headers=headers)
    ).json()
    assert [d["id"] for d in by_job] == [scia["id"]] == [d["id"] for d in by_customer]

    def documents_check(body: dict) -> tuple[str, str]:
        check = next(c for c in body["checks"] if c["code"] == "documents")
        return check["state"], check["text"]

    completion = (await api_client.get(f"/api/v1/jobs/{job_id}/completion", headers=headers)).json()
    assert documents_check(completion) == ("not_applicable", "None recorded for the organization")

    await api_client.post(
        "/api/v1/documents",
        headers=headers,
        **_upload(kind="authorization", title="Operational authorisation", valid_until="2000-01-01"),
    )
    state, text_ = documents_check(
        (await api_client.get(f"/api/v1/jobs/{job_id}/completion", headers=headers)).json()
    )
    assert state == "open"
    assert "Authorization 'Operational authorisation' valid until 2000-01-01" in text_


async def test_the_file_columns_cannot_be_rewritten_or_deleted(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    document = (
        await api_client.post("/api/v1/documents", headers=headers, **_upload(kind="other", title="Bewijs"))
    ).json()
    engine = create_async_engine(get_settings().database_url)
    statements = [
        ("UPDATE documents SET sha256_checksum = repeat('0', 64) WHERE id = :id", "permission denied"),
        ("UPDATE documents SET job_id = NULL WHERE id = :id", "permission denied"),
        ("DELETE FROM documents WHERE id = :id", "permission denied"),
    ]
    try:
        for sql, error in statements:
            async with async_sessionmaker(engine)() as session:
                with pytest.raises(DBAPIError, match=error):
                    async with session.begin():
                        await session.execute(
                            text("SELECT set_config('app.current_org_id', :org, true)"),
                            {"org": str(member["org_id"])},
                        )
                        await session.execute(text(sql), {"id": uuid.UUID(document["id"])})
    finally:
        await engine.dispose()
