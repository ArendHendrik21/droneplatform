"""GET/POST/PATCH /customers - Customer management (PROJECT_SPEC.md §2, §5;
docs/adr N/A - see the Customer field-scope reasoning in the commit message:
name/contact_email/contact_phone is the correct minimal set per
SECURITY.md §22 data minimization, not an artificially small placeholder).
"""

import uuid

import httpx

from app.users.models import OrganizationRole
from tests.integration.conftest import requires_database

pytestmark = requires_database


async def test_create_and_get_customer(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}

    create = await api_client.post(
        "/api/v1/customers",
        json={
            "name": "Van Dijk Farms",
            "contact_email": "info@vandijk.example",
            "contact_phone": "0612345678",
        },
        headers=headers,
    )
    assert create.status_code == 201
    customer_id = create.json()["id"]
    assert create.json()["name"] == "Van Dijk Farms"

    get_response = await api_client.get(f"/api/v1/customers/{customer_id}", headers=headers)
    assert get_response.status_code == 200
    assert get_response.json()["contact_email"] == "info@vandijk.example"


async def test_list_customers_is_paginated_and_ordered(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    for name in ["Charlie Farms", "Alpha Farms", "Bravo Farms"]:
        await api_client.post("/api/v1/customers", json={"name": name}, headers=headers)

    response = await api_client.get("/api/v1/customers?limit=2", headers=headers)
    assert response.status_code == 200
    names = [c["name"] for c in response.json()]
    assert names == ["Alpha Farms", "Bravo Farms"]  # ordered, limited to 2


async def test_update_customer_partial_fields(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    create = await api_client.post(
        "/api/v1/customers", json={"name": "Original Name", "contact_phone": "0600000000"}, headers=headers
    )
    customer_id = create.json()["id"]

    update = await api_client.patch(
        f"/api/v1/customers/{customer_id}", json={"contact_email": "new@example.com"}, headers=headers
    )
    assert update.status_code == 200
    assert update.json()["name"] == "Original Name"  # untouched
    assert update.json()["contact_phone"] == "0600000000"  # untouched
    assert update.json()["contact_email"] == "new@example.com"  # changed


async def test_customer_is_isolated_per_organization(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    org_a = await make_org_member()
    org_b = await make_org_member()
    headers_a = {"Authorization": f"Bearer {mint_token(user_id=org_a['user_id'])}"}
    headers_b = {"Authorization": f"Bearer {mint_token(user_id=org_b['user_id'])}"}

    create = await api_client.post("/api/v1/customers", json={"name": "Org A's customer"}, headers=headers_a)
    customer_id = create.json()["id"]

    cross_org_get = await api_client.get(f"/api/v1/customers/{customer_id}", headers=headers_b)
    assert cross_org_get.status_code == 404

    cross_org_list = await api_client.get("/api/v1/customers", headers=headers_b)
    assert cross_org_list.json() == []


async def test_read_only_customer_role_is_denied(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member(role=OrganizationRole.READ_ONLY_CUSTOMER)
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}

    list_response = await api_client.get("/api/v1/customers", headers=headers)
    assert list_response.status_code == 403

    create_response = await api_client.post("/api/v1/customers", json={"name": "X"}, headers=headers)
    assert create_response.status_code == 403


async def test_operator_role_can_manage_customers(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    # PROJECT_SPEC.md §2: the operator's own duty list includes registering a
    # job, which requires selecting/creating a customer - not office/admin only.
    member = await make_org_member(role=OrganizationRole.OPERATOR)
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}

    response = await api_client.post(
        "/api/v1/customers", json={"name": "Operator-created customer"}, headers=headers
    )
    assert response.status_code == 201


async def test_get_nonexistent_customer_returns_404(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}

    response = await api_client.get(f"/api/v1/customers/{uuid.uuid4()}", headers=headers)
    assert response.status_code == 404
