"""POST /properties/{id}/boundary/from-brp: take the boundary from BRP
Gewaspercelen at a point. The PDOK call (app.properties.brp._get_json) is
replaced by a canned response in the shape the live API returns
(properties category/gewas/gewascode/jaar/status, lon/lat order)."""

import httpx
import pytest

from app.properties import brp
from tests.integration.conftest import requires_database

pytestmark = requires_database


def _square(lon: float, lat: float, size: float) -> dict:
    return {
        "type": "Polygon",
        "coordinates": [
            [[lon, lat], [lon + size, lat], [lon + size, lat + size], [lon, lat + size], [lon, lat]]
        ],
    }


# A ditch running through the point, a big wheat parcel and a smaller onion
# parcel that both contain it: the smallest real parcel wins.
CANNED = {
    "type": "FeatureCollection",
    "features": [
        {"id": "ditch-1", "type": "Feature", "geometry": _square(5.7340, 52.5470, 0.0030),
         "properties": {"category": "Landschapselement", "gewas": "Sloot", "gewascode": 343,
                        "jaar": 2025, "status": "Definitief"}},
        {"id": "wheat-1", "type": "Feature", "geometry": _square(5.7330, 52.5460, 0.0040),
         "properties": {"category": "Bouwland", "gewas": "Tarwe, winter-", "gewascode": 233,
                        "jaar": 2025, "status": "Definitief"}},
        {"id": "onion-1", "type": "Feature", "geometry": _square(5.7345, 52.5475, 0.0010),
         "properties": {"category": "Bouwland", "gewas": "Uien, zaai-", "gewascode": 262,
                        "jaar": 2025, "status": "Definitief"}},
    ],
}


@pytest.fixture
def pdok(monkeypatch):
    calls: list[tuple[str, dict]] = []

    async def fake_get_json(url, params):
        calls.append((url, params))
        return CANNED

    monkeypatch.setattr(brp, "_get_json", fake_get_json)
    return calls


async def _property(api_client, mint_token, make_org_member) -> tuple[dict, str]:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    prop = await api_client.post("/api/v1/properties", json={"name": "Dronten"}, headers=headers)
    return headers, prop.json()["id"]


async def test_the_smallest_parcel_at_the_point_becomes_the_boundary(
    api_client: httpx.AsyncClient, mint_token, make_org_member, pdok
) -> None:
    headers, property_id = await _property(api_client, mint_token, make_org_member)
    response = await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/from-brp",
        json={"latitude": 52.5480, "longitude": 5.7350},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["source_type"] == "imported"
    assert body["source_reference"] == "BRP Gewaspercelen 2025 (definitief), Uien, zaai- (262), id onion-1"
    assert 0.5 * 10_000 < body["area_m2"] < 0.9 * 10_000  # 0.001° x 0.001° near 52.5° N ≈ 0.75 ha
    url, params = pdok[0]
    assert url.endswith("/collections/brpgewas/items")
    assert params["bbox"].startswith("5.733500,52.546500")


async def test_point_outside_the_netherlands_is_refused_without_a_call(
    api_client: httpx.AsyncClient, mint_token, make_org_member, pdok
) -> None:
    headers, property_id = await _property(api_client, mint_token, make_org_member)
    # Swapped latitude and longitude - the usual mistake.
    response = await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/from-brp",
        json={"latitude": 5.7350, "longitude": 52.5480},
        headers=headers,
    )
    assert response.status_code == 422
    assert "swapped" in response.json()["detail"]
    assert pdok == []


async def test_no_parcel_at_the_point(
    api_client: httpx.AsyncClient, mint_token, make_org_member, pdok
) -> None:
    headers, property_id = await _property(api_client, mint_token, make_org_member)
    response = await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/from-brp",
        json={"latitude": 52.30, "longitude": 5.10},
        headers=headers,
    )
    assert response.status_code == 404


async def test_pdok_down_is_a_bad_gateway(
    api_client: httpx.AsyncClient, mint_token, make_org_member, monkeypatch
) -> None:
    async def failing(url, params):
        raise brp.BrpUnavailableError("BRP Gewaspercelen (PDOK) could not be reached: timeout")

    monkeypatch.setattr(brp, "_get_json", failing)
    headers, property_id = await _property(api_client, mint_token, make_org_member)
    response = await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/from-brp",
        json={"latitude": 52.548, "longitude": 5.735},
        headers=headers,
    )
    assert response.status_code == 502
    history = await api_client.get(f"/api/v1/properties/{property_id}/boundary/history", headers=headers)
    assert history.json() == []
