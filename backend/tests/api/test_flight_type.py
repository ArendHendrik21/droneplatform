"""API/schema exposure of flight_type (PROJECT_SPEC.md §3, §9, §11;
FLIGHT_DATA_SPEC.md §7), plus tenant isolation for it.

No current DJI/XAG parser can produce a reconnaissance flight (see
app.flights.normalization.service.determine_flight_type) - reconnaissance
flights here are seeded directly, via the same elevated-role pattern
make_org_member already uses (tests/api/conftest.py), the same way a future
reconnaissance-producing parser or operator-input path eventually would.
This proves the API/schema layer correctly exposes flight_type regardless
of type, not that a parser can produce one yet.
"""

import uuid

import httpx
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.flights.ingestion.models import SourceFormat
from app.flights.normalization.models import Flight, FlightType
from app.jobs.models import Job
from app.processing.models import ProcessingRun
from tests.integration.conftest import requires_database

pytestmark = requires_database


async def _seed_flight(*, organization_id: uuid.UUID, flight_type: FlightType) -> uuid.UUID:
    engine = create_async_engine(get_settings().migrations_database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as session, session.begin():
            job = Job(organization_id=organization_id, reference="Reconnaissance test job")
            session.add(job)
            await session.flush()

            run = ProcessingRun(
                organization_id=organization_id, job_id=job.id, task_type="flight_parse"
            )
            session.add(run)
            await session.flush()

            flight = Flight(
                organization_id=organization_id,
                job_id=job.id,
                processing_run_id=run.id,
                source_format=SourceFormat.DJI_KML,
                parser_version="1",
                flight_type=flight_type,
                aircraft_manufacturer="DJI",
            )
            session.add(flight)
            await session.flush()
            return flight.id
    finally:
        await engine.dispose()


async def test_reconnaissance_flight_type_is_exposed_via_flight_detail_api(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    flight_id = await _seed_flight(organization_id=member["org_id"], flight_type=FlightType.RECONNAISSANCE)

    response = await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers)
    assert response.status_code == 200
    assert response.json()["flight_type"] == "reconnaissance"


async def test_application_flight_type_is_exposed_via_flight_detail_api(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    flight_id = await _seed_flight(organization_id=member["org_id"], flight_type=FlightType.APPLICATION)

    response = await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers)
    assert response.status_code == 200
    assert response.json()["flight_type"] == "application"


async def test_flight_type_is_exposed_in_job_flight_list(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    member = await make_org_member()
    headers = {"Authorization": f"Bearer {mint_token(user_id=member['user_id'])}"}
    flight_id = await _seed_flight(organization_id=member["org_id"], flight_type=FlightType.RECONNAISSANCE)

    flight = await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers)
    job_id = flight.json()["job_id"]

    response = await api_client.get(f"/api/v1/jobs/{job_id}/flights", headers=headers)
    assert response.status_code == 200
    [entry] = response.json()
    assert entry["flight_type"] == "reconnaissance"


async def test_flight_type_does_not_leak_across_organizations(
    api_client: httpx.AsyncClient, mint_token, make_org_member
) -> None:
    org_a = await make_org_member()
    org_b = await make_org_member()
    headers_b = {"Authorization": f"Bearer {mint_token(user_id=org_b['user_id'])}"}
    flight_id = await _seed_flight(organization_id=org_a["org_id"], flight_type=FlightType.RECONNAISSANCE)

    response = await api_client.get(f"/api/v1/flights/{flight_id}", headers=headers_b)
    assert response.status_code == 404
