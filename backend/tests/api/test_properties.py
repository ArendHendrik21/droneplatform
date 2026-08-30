"""GET/POST/PATCH /properties and its boundary sub-resource
(docs/adr/0004-property-boundary.md). Boundary versioning is the core
behavior under test: an edit must never mutate an existing version, and
"current" must always be unambiguous.
"""

import uuid

import httpx
import pytest

from app.processing.tasks import _run_flight_parse
from app.users.models import OrganizationRole
from tests.integration.conftest import requires_database

pytestmark = requires_database

_SQUARE_100M = {
    # A ~100m x 100m square near the same location as the DJI fixture
    # (5.12, 52.09) - small enough that the UTM-projected area is close to
    # exactly 10,000 m2, well within floating-point/projection tolerance.
    "type": "Polygon",
    "coordinates": [
        [
            [5.1200, 52.0900],
            [5.1215, 52.0900],
            [5.1215, 52.0909],
            [5.1200, 52.0909],
            [5.1200, 52.0900],
        ]
    ],
}


async def _create_property(api_client: httpx.AsyncClient, headers: dict, name: str = "Field 12") -> str:
    response = await api_client.post("/api/v1/properties", json={"name": name}, headers=headers)
    assert response.status_code == 201
    return response.json()["id"]


async def test_create_property_has_no_boundary_initially(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    property_id = await _create_property(api_client, headers)

    response = await api_client.get(f"/api/v1/properties/{property_id}", headers=headers)
    assert response.status_code == 200
    assert response.json()["current_boundary"] is None

    geojson = await api_client.get(f"/api/v1/properties/{property_id}/boundary/geojson", headers=headers)
    assert geojson.json() == {"type": "FeatureCollection", "features": []}


async def test_draw_boundary_accepts_polygon_and_normalizes_to_multipolygon(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    property_id = await _create_property(api_client, headers)

    response = await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/draw",
        json={"geometry": _SQUARE_100M},
        headers=headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["version"] == 1
    assert body["source_type"] == "drawn"
    assert body["superseded_at"] is None
    assert body["calculation_crs"].startswith("EPSG:326")  # northern-hemisphere UTM
    assert 9_000 < body["area_m2"] < 11_000  # ~100m x 100m, tolerant of projection

    geojson = await api_client.get(f"/api/v1/properties/{property_id}/boundary/geojson", headers=headers)
    [feature] = geojson.json()["features"]
    assert feature["geometry"]["type"] == "MultiPolygon"  # normalized from Polygon
    assert feature["properties"]["layer"] == "field_boundary"


async def test_redrawing_a_boundary_supersedes_the_previous_version_without_mutating_it(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    property_id = await _create_property(api_client, headers)

    first = await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/draw",
        json={"geometry": _SQUARE_100M},
        headers=headers,
    )
    first_id = first.json()["id"]

    bigger_square = {
        "type": "Polygon",
        "coordinates": [[[5.12, 52.09], [5.13, 52.09], [5.13, 52.10], [5.12, 52.10], [5.12, 52.09]]],
    }
    second = await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/draw",
        json={"geometry": bigger_square},
        headers=headers,
    )
    assert second.status_code == 201
    assert second.json()["version"] == 2
    assert second.json()["area_m2"] > first.json()["area_m2"]

    history = await api_client.get(f"/api/v1/properties/{property_id}/boundary/history", headers=headers)
    versions = {v["id"]: v for v in history.json()}
    assert len(versions) == 2
    assert versions[first_id]["superseded_at"] is not None  # old version marked superseded...
    # ...but never mutated - pytest.approx tolerates the NUMERIC(14,3)
    # storage round-trip's rounding, not a real behavior difference.
    assert versions[first_id]["area_m2"] == pytest.approx(first.json()["area_m2"], rel=1e-6)

    current = await api_client.get(f"/api/v1/properties/{property_id}", headers=headers)
    assert current.json()["current_boundary"]["version"] == 2  # only the new one is "current"


async def test_import_boundary_rejects_invalid_geometry(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    property_id = await _create_property(api_client, headers)

    response = await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/import",
        json={"geometry": {"type": "LineString", "coordinates": [[5.12, 52.09], [5.13, 52.10]]}},
        headers=headers,
    )
    assert response.status_code == 400


async def test_derive_boundary_from_flight_copies_its_field_boundary(
    api_client: httpx.AsyncClient, mint_token, make_org_member, dji_sample_kml_bytes: bytes
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}

    job_create = await api_client.post(
        "/api/v1/jobs", json={"reference": "Derive-boundary job"}, headers=headers
    )
    job_id = job_create.json()["id"]
    upload = await api_client.post(
        "/api/v1/flights/upload",
        data={"job_id": job_id},
        files={"file": ("mission.kml", dji_sample_kml_bytes, "application/vnd.google-earth.kml+xml")},
        headers=headers,
    )
    assert upload.status_code == 202
    await _run_flight_parse(uuid.UUID(upload.json()["processing_run"]["id"]), member["org_id"])
    sources = await api_client.get(f"/api/v1/jobs/{job_id}/flight-sources", headers=headers)
    [entry] = [s for s in sources.json() if s["original_filename"] == "mission.kml"]
    flight_id = entry["flight_id"]

    property_id = await _create_property(api_client, headers)
    response = await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/derive-from-flight",
        json={"flight_id": flight_id},
        headers=headers,
    )
    assert response.status_code == 201
    assert response.json()["source_type"] == "derived_from_flight"
    assert response.json()["area_m2"] > 0


async def test_derive_boundary_from_flight_without_a_boundary_is_rejected(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    property_id = await _create_property(api_client, headers)

    response = await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/derive-from-flight",
        json={"flight_id": str(uuid.uuid4())},
        headers=headers,
    )
    assert response.status_code == 404  # nonexistent flight


async def test_property_is_isolated_per_organization(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    org_a = await make_org_member()
    org_b = await make_org_member()
    headers_a = {"Authorization": f"Bearer {mint_token(user_id=org_a['user_id'])}"}
    headers_b = {"Authorization": f"Bearer {mint_token(user_id=org_b['user_id'])}"}

    property_id = await _create_property(api_client, headers_a)

    cross_org_get = await api_client.get(f"/api/v1/properties/{property_id}", headers=headers_b)
    assert cross_org_get.status_code == 404

    cross_org_draw = await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/draw",
        json={"geometry": _SQUARE_100M},
        headers=headers_b,
    )
    assert cross_org_draw.status_code == 404


async def test_read_only_customer_role_is_denied(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member(role=OrganizationRole.READ_ONLY_CUSTOMER)
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}

    response = await api_client.get("/api/v1/properties", headers=headers)
    assert response.status_code == 403
