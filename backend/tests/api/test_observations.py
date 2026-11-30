"""Observations through the API (TESTING.md §9a; docs/adr/0009-observations.md):
operator entries are signed at creation, proposals only become findings
through a recorded review, resends are idempotent, history spans seasons,
nothing is deleted."""

import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.observations.models import ObservationCategory
from app.observations.service import new_proposal
from app.shared.db import tenant_session
from tests.integration.conftest import requires_database

pytestmark = requires_database

POINT = {"type": "Point", "coordinates": [5.735, 52.548]}


async def _member(make_org_member, mint_token):
    member = await make_org_member()
    return member, {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}


async def _property(api_client: httpx.AsyncClient, headers: dict, name: str = "Kavel 12") -> str:
    return (await api_client.post("/api/v1/properties", json={"name": name}, headers=headers)).json()["id"]


def _body(property_id: str, **overrides) -> dict:
    body = {
        "id": str(uuid.uuid4()),
        "property_id": property_id,
        "geometry": POINT,
        "observed_at": "2026-06-01T09:15:00+02:00",
        "category": "damage",
        "description": "Wildschade langs de sloot, ongeveer 20 m",
        "severity": "medium",
    }
    body.update(overrides)
    return body


async def test_operator_entry_is_signed_and_a_resend_is_recognised(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    property_id = await _property(api_client, headers)
    body = _body(property_id)

    created = await api_client.post("/api/v1/observations", json=body, headers=headers)
    assert created.status_code == 201, created.text
    obs = created.json()
    assert obs["id"] == body["id"]  # the device's id is kept
    assert obs["origin"] == "operator_manual"
    assert obs["status"] == "accepted"
    assert obs["signed_by_user_id"] == str(member["user_id"])
    assert obs["signed_at"] is not None
    assert obs["geometry"] == {"type": "Point", "coordinates": [5.735, 52.548]}

    # Offline device sends it again: same observation, not a duplicate.
    again = await api_client.post("/api/v1/observations", json=body, headers=headers)
    assert again.status_code == 200
    assert again.json()["id"] == body["id"]
    listed = (await api_client.get(f"/api/v1/properties/{property_id}/observations", headers=headers)).json()
    assert len(listed) == 1

    # Same id, different content: a conflict, never a silent overwrite.
    changed = await api_client.post(
        "/api/v1/observations", json={**body, "description": "iets anders"}, headers=headers
    )
    assert changed.status_code == 409


async def test_history_spans_seasons_and_can_be_filtered(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _member(make_org_member, mint_token)
    property_id = await _property(api_client, headers)
    for when in ("2025-06-10T10:00:00+02:00", "2026-06-01T10:00:00+02:00"):
        assert (
            await api_client.post(
                "/api/v1/observations", json=_body(property_id, observed_at=when), headers=headers
            )
        ).status_code == 201

    url = f"/api/v1/properties/{property_id}/observations"
    everything = (await api_client.get(url, headers=headers)).json()
    assert [o["observed_at"][:4] for o in everything] == ["2026", "2025"]
    season = await api_client.get(
        f"/api/v1/properties/{property_id}/observations",
        params={"observed_from": "2026-01-01T00:00:00Z", "observed_to": "2027-01-01T00:00:00Z"},
        headers=headers,
    )
    assert [o["observed_at"][:4] for o in season.json()] == ["2026"]


async def test_a_proposal_becomes_a_finding_only_through_review(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    property_id = await _property(api_client, headers)

    async with tenant_session(member["org_id"]) as session:
        proposal = new_proposal(
            organization_id=member["org_id"],
            property_id=uuid.UUID(property_id),
            job_id=None,
            geometry_wkt="POINT (5.735 52.548)",
            observed_at=datetime(2026, 6, 1, tzinfo=UTC),
            category=ObservationCategory.CROP_CONDITION,
            description="NDVI 0,21 lager dan het perceelgemiddelde over 340 m2",
        )
        session.add(proposal)
        second = new_proposal(
            organization_id=member["org_id"],
            property_id=uuid.UUID(property_id),
            job_id=None,
            geometry_wkt="POINT (5.736 52.549)",
            observed_at=datetime(2026, 6, 1, tzinfo=UTC),
            category=ObservationCategory.CROP_CONDITION,
            description="Afwijking van 2,1 standaardafwijkingen",
        )
        session.add(second)
        proposal_id, second_id = proposal.id, second.id

    stored = (await api_client.get(f"/api/v1/observations/{proposal_id}", headers=headers)).json()
    assert stored["status"] == "proposed"
    assert stored["signed_by_user_id"] is None

    amend_without_change = await api_client.post(
        f"/api/v1/observations/{proposal_id}/review", json={"decision": "amended"}, headers=headers
    )
    assert amend_without_change.status_code == 409

    amended = await api_client.post(
        f"/api/v1/observations/{proposal_id}/review",
        json={
            "decision": "amended",
            "note": "In het veld bekeken",
            "changes": {"description": "Lichtere plek in het gewas, ca. 300 m2", "severity": "low"},
        },
        headers=headers,
    )
    assert amended.status_code == 200, amended.text
    assert amended.json()["status"] == "amended"
    assert amended.json()["signed_by_user_id"] == str(member["user_id"])
    assert amended.json()["description"] == "Lichtere plek in het gewas, ca. 300 m2"

    rejected = await api_client.post(
        f"/api/v1/observations/{second_id}/review", json={"decision": "rejected"}, headers=headers
    )
    assert rejected.json()["status"] == "rejected"
    # A decided proposal cannot be reviewed again.
    again = await api_client.post(
        f"/api/v1/observations/{second_id}/review", json={"decision": "accepted"}, headers=headers
    )
    assert again.status_code == 409

    listed = (await api_client.get(f"/api/v1/properties/{property_id}/observations", headers=headers)).json()
    assert [o["id"] for o in listed] == [str(proposal_id)]
    with_rejected = await api_client.get(
        f"/api/v1/properties/{property_id}/observations", params={"include_rejected": True}, headers=headers
    )
    assert len(with_rejected.json()) == 2


async def test_editing_a_finding_resigns_it_and_links_a_follow_up(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    _, headers = await _member(make_org_member, mint_token)
    property_id = await _property(api_client, headers)
    job_id = (
        await api_client.post(
            "/api/v1/jobs", json={"reference": "Nabehandeling", "property_id": property_id}, headers=headers
        )
    ).json()["id"]
    obs = (
        await api_client.post("/api/v1/observations", json=_body(property_id, job_id=job_id), headers=headers)
    ).json()
    record = (
        await api_client.post(
            f"/api/v1/jobs/{job_id}/application-records", json={"product_name": "X"}, headers=headers
        )
    ).json()

    edited = await api_client.patch(
        f"/api/v1/observations/{obs['id']}",
        json={"severity": "high", "follow_up_application_record_id": record["id"]},
        headers=headers,
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["status"] == "amended"
    assert edited.json()["follow_up_application_record_id"] == record["id"]

    for_job = (await api_client.get(f"/api/v1/jobs/{job_id}/observations", headers=headers)).json()
    assert [o["id"] for o in for_job] == [obs["id"]]


async def test_validation_access_and_no_deletion(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member, headers = await _member(make_org_member, mint_token)
    property_id = await _property(api_client, headers)
    other_property = await _property(api_client, headers, "Kavel 13")
    job_id = (
        await api_client.post(
            "/api/v1/jobs", json={"reference": "J", "property_id": other_property}, headers=headers
        )
    ).json()["id"]

    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    for body in (
        _body(property_id, observed_at=future),
        _body(property_id, observed_at="2026-06-01T09:15:00"),  # no time zone
        _body(property_id, geometry={"type": "LineString", "coordinates": [[5.7, 52.5], [5.8, 52.6]]}),
        _body(property_id, description="   "),
        _body(property_id, job_id=job_id),  # job on another property
    ):
        response = await api_client.post("/api/v1/observations", json=body, headers=headers)
        assert response.status_code == 422, (body, response.text)

    # A spot far from the parcel is refused with the distance.
    square = {
        "type": "Polygon",
        "coordinates": [[[5.73, 52.54], [5.74, 52.54], [5.74, 52.55], [5.73, 52.55], [5.73, 52.54]]],
    }
    await api_client.post(
        f"/api/v1/properties/{property_id}/boundary/import", json={"geometry": square}, headers=headers
    )
    far = await api_client.post(
        "/api/v1/observations",
        json=_body(property_id, geometry={"type": "Point", "coordinates": [5.3, 52.2]}),
        headers=headers,
    )
    assert far.status_code == 422 and "km from the parcel" in far.text

    obs = (await api_client.post("/api/v1/observations", json=_body(property_id), headers=headers)).json()
    assert (await api_client.delete(f"/api/v1/observations/{obs['id']}", headers=headers)).status_code == 405

    _, other = await _member(make_org_member, mint_token)
    assert (await api_client.get(f"/api/v1/observations/{obs['id']}", headers=other)).status_code == 404
    assert (
        await api_client.post("/api/v1/observations", json=_body(property_id), headers=other)
    ).status_code == 404

    engine = create_async_engine(get_settings().database_url)
    try:
        async with async_sessionmaker(engine)() as session:
            with pytest.raises(DBAPIError, match="permission denied"):
                async with session.begin():
                    await session.execute(
                        text("SELECT set_config('app.current_org_id', :org, true)"),
                        {"org": str(member["org_id"])},
                    )
                    await session.execute(
                        text("DELETE FROM observations WHERE id = :id"), {"id": uuid.UUID(obs["id"])}
                    )
    finally:
        await engine.dispose()


async def test_only_signed_findings_reach_the_customer_report(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    from app.reports.tasks import _run_report_generate

    member, headers = await _member(make_org_member, mint_token)
    property_id = await _property(api_client, headers)
    job_id = (
        await api_client.post(
            "/api/v1/jobs", json={"reference": "Rapport", "property_id": property_id}, headers=headers
        )
    ).json()["id"]
    await api_client.post(
        "/api/v1/observations",
        json=_body(property_id, job_id=job_id, description="Plas in de noordhoek"),
        headers=headers,
    )
    async with tenant_session(member["org_id"]) as session:
        session.add(
            new_proposal(
                organization_id=member["org_id"],
                property_id=uuid.UUID(property_id),
                job_id=uuid.UUID(job_id),
                geometry_wkt="POINT (5.736 52.549)",
                observed_at=datetime(2026, 6, 1, tzinfo=UTC),
                category=ObservationCategory.CROP_CONDITION,
                description="Ongecontroleerd voorstel van het systeem",
            )
        )

    created = (await api_client.post(f"/api/v1/jobs/{job_id}/reports", json={}, headers=headers)).json()
    await _run_report_generate(uuid.UUID(created["id"]), member["org_id"])
    report = (await api_client.get(f"/api/v1/reports/{created['id']}", headers=headers)).json()
    items = report["snapshot"]["sections"]["observations"]["items"]
    assert [i["description"] for i in items] == ["Plas in de noordhoek"]
    assert items[0]["number"] == 1 and items[0]["category_label"] == "Schade"
    assert "Ongecontroleerd voorstel" not in str(report["snapshot"])
