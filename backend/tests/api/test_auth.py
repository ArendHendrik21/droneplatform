"""Proves the Supabase Auth + organization-authorization wiring end-to-end
over real HTTP (TESTING.md §10): a request only succeeds with a valid,
correctly-signed, unexpired token belonging to a user who is actually a
member of the organization they're scoped to - never on a client-supplied
claim alone (ARCHITECTURE.md §19).
"""

import uuid

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.users.models import OrganizationMember, OrganizationRole
from tests.integration.conftest import requires_database

pytestmark = requires_database


async def test_missing_authorization_header_is_rejected(api_client: httpx.AsyncClient) -> None:
    response = await api_client.get("/api/v1/me")
    assert response.status_code == 401


async def test_malformed_bearer_token_is_rejected(api_client: httpx.AsyncClient) -> None:
    response = await api_client.get("/api/v1/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert response.status_code == 401


async def test_expired_token_is_rejected(api_client, mint_token, make_org_member) -> None:
    member = await make_org_member()
    token = mint_token(user_id=member["user_id"], expires_in=-60)
    response = await api_client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


async def test_valid_token_without_any_membership_is_forbidden(api_client, mint_token) -> None:
    # A syntactically valid, correctly-signed token for a user who was never
    # provisioned into any organization - the request must still be rejected.
    token = mint_token(user_id=uuid.uuid4())
    response = await api_client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 403


async def test_valid_member_can_read_their_own_context(api_client, mint_token, make_org_member) -> None:
    member = await make_org_member()
    token = mint_token(user_id=member["user_id"])

    response = await api_client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    body = response.json()
    assert body["user_id"] == str(member["user_id"])
    assert body["organization_id"] == str(member["org_id"])
    assert body["role"] == OrganizationRole.OWNER.value
    assert body["organization_name"] == "Test Org"


async def test_ambiguous_organization_requires_header(api_client, mint_token, make_org_member) -> None:
    org_a = await make_org_member()
    org_b = await make_org_member()

    # Reuse org_a's user_id as a second membership in org_b, so this one user
    # belongs to two organizations - a real multi-org operator scenario.
    settings = get_settings()
    owner_engine = create_async_engine(settings.migrations_database_url)
    owner_factory = async_sessionmaker(owner_engine, expire_on_commit=False)
    async with owner_factory() as session, session.begin():
        session.add(
            OrganizationMember(
                organization_id=org_b["org_id"], user_id=org_a["user_id"], role=OrganizationRole.OPERATOR
            )
        )
    await owner_engine.dispose()

    token = mint_token(user_id=org_a["user_id"])
    headers = {"Authorization": f"Bearer {token}"}

    without_header = await api_client.get("/api/v1/me", headers=headers)
    assert without_header.status_code == 400

    with_header = await api_client.get(
        "/api/v1/me", headers={**headers, "X-Organization-Id": str(org_b["org_id"])}
    )
    assert with_header.status_code == 200
    assert with_header.json()["organization_id"] == str(org_b["org_id"])


async def test_cannot_specify_an_organization_one_is_not_a_member_of(
    api_client, mint_token, make_org_member
) -> None:
    org_a = await make_org_member()
    org_b = await make_org_member()
    token = mint_token(user_id=org_a["user_id"])

    response = await api_client.get(
        "/api/v1/me", headers={"Authorization": f"Bearer {token}", "X-Organization-Id": str(org_b["org_id"])}
    )
    assert response.status_code == 403


async def test_organization_a_cannot_retrieve_organization_bs_job_by_known_id(
    api_client, mint_token, make_org_member
) -> None:
    org_a = await make_org_member()
    org_b = await make_org_member()

    token_b = mint_token(user_id=org_b["user_id"])
    create_response = await api_client.post(
        "/api/v1/jobs", json={"reference": "Org B job"}, headers={"Authorization": f"Bearer {token_b}"}
    )
    assert create_response.status_code == 201
    job_id = create_response.json()["id"]

    token_a = mint_token(user_id=org_a["user_id"])
    response = await api_client.get(
        f"/api/v1/jobs/{job_id}", headers={"Authorization": f"Bearer {token_a}"}
    )
    # RLS makes a cross-tenant row indistinguishable from a nonexistent one
    # (SECURITY.md §16) - both are a plain 404, never a 403 that would confirm
    # the id belongs to someone else.
    assert response.status_code == 404
