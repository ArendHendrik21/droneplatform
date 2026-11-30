"""properties.parcel_reference (alembic 0012): entered once on the
property, inherited by new Application records unless the operator types
another."""

import httpx

from tests.integration.conftest import requires_database

pytestmark = requires_database


async def _setup(api_client: httpx.AsyncClient, mint_token, make_org_member, parcel: str | None):
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    body = {"name": "Field 12"} | ({"parcel_reference": parcel} if parcel is not None else {})
    prop = (await api_client.post("/api/v1/properties", json=body, headers=headers)).json()
    job = (
        await api_client.post(
            "/api/v1/jobs", json={"reference": "Parcel job", "property_id": prop["id"]}, headers=headers
        )
    ).json()
    return headers, prop, job


async def test_property_stores_and_clears_the_parcel_reference(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    headers, prop, _ = await _setup(api_client, mint_token, make_org_member, " NL-0123456789 ")
    assert prop["parcel_reference"] == "NL-0123456789"

    cleared = await api_client.patch(
        f"/api/v1/properties/{prop['id']}", json={"parcel_reference": "  "}, headers=headers
    )
    assert cleared.json()["parcel_reference"] is None


async def test_new_record_inherits_the_parcel_reference(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    headers, prop, job = await _setup(api_client, mint_token, make_org_member, "NL-0123456789")

    record = (
        await api_client.post(
            f"/api/v1/jobs/{job['id']}/application-records", json={"product_name": "X"}, headers=headers
        )
    ).json()
    assert record["parcel_reference"] == "NL-0123456789"
    provenance = record["provenance"]["parcel_reference"]
    assert provenance["derivation_type"] == "user_entered"
    assert provenance["source_format"] == "property"
    assert prop["id"] in provenance["source_field"]
    assert "parcel_reference" not in record["missing_fields"]


async def test_a_typed_parcel_reference_wins(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    headers, _, job = await _setup(api_client, mint_token, make_org_member, "NL-0123456789")
    record = (
        await api_client.post(
            f"/api/v1/jobs/{job['id']}/application-records",
            json={"parcel_reference": "NL-9999"},
            headers=headers,
        )
    ).json()
    assert record["parcel_reference"] == "NL-9999"
    assert record["provenance"]["parcel_reference"]["source_format"] != "property"


async def test_no_parcel_on_the_property_leaves_it_missing(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    headers, _, job = await _setup(api_client, mint_token, make_org_member, None)
    record = (
        await api_client.post(
            f"/api/v1/jobs/{job['id']}/application-records", json={"product_name": "X"}, headers=headers
        )
    ).json()
    assert record["parcel_reference"] is None
    assert "parcel_reference" in record["missing_fields"]
