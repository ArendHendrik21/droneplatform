"""Flights endpoints are staff-only, like Customers/Properties/Jobs
(docs/BACKLOG.md item 10, SECURITY.md §4, §6): a read_only_customer member has
no product surface yet, so every flight endpoint answers 403 before it looks
anything up - deny by default, not a guessed partial view."""

import uuid

import httpx
import pytest

from app.users.models import OrganizationRole
from tests.integration.conftest import requires_database

pytestmark = requires_database

_ID = uuid.uuid4()

_ENDPOINTS = [
    ("GET", f"/api/v1/flights/{_ID}"),
    ("GET", f"/api/v1/flights/{_ID}/map"),
    ("GET", f"/api/v1/flights/{_ID}/provenance"),
    ("GET", f"/api/v1/flights/{_ID}/export"),
    ("POST", f"/api/v1/flights/{_ID}/reprocess"),
    ("GET", f"/api/v1/processing-runs/{_ID}"),
    ("GET", f"/api/v1/flights/source-files/{_ID}/rows"),
    ("POST", f"/api/v1/flights/source-files/{_ID}/rows/0/attach"),
]


@pytest.mark.parametrize(("method", "path"), _ENDPOINTS)
async def test_read_only_customer_is_denied_on_every_flight_endpoint(
    api_client: httpx.AsyncClient, mint_token, make_org_member, method: str, path: str
) -> None:
    member = await make_org_member(role=OrganizationRole.READ_ONLY_CUSTOMER)
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    response = await api_client.request(
        method, path, headers=headers, json={"flight_id": str(uuid.uuid4())} if method == "POST" else None
    )
    assert response.status_code == 403


async def test_read_only_customer_cannot_upload(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    member = await make_org_member(role=OrganizationRole.READ_ONLY_CUSTOMER)
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    response = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": str(uuid.uuid4())},
        files={"file": ("mission.kml", dji_sample_kml_bytes, "application/vnd.google-earth.kml+xml")},
        headers=headers,
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "role", [OrganizationRole.OPERATOR, OrganizationRole.OFFICE_STAFF, OrganizationRole.ADMINISTRATOR]
)
async def test_staff_roles_pass_the_role_check(
    api_client: httpx.AsyncClient, mint_token, make_org_member, role: OrganizationRole
) -> None:
    member = await make_org_member(role=role)
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    # Past the role check, an unknown flight is simply not found.
    response = await api_client.get(f"/api/v1/flights/{uuid.uuid4()}", headers=headers)
    assert response.status_code == 404
