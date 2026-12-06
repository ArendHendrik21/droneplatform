"""scripts/seed_demo_data.py runs the real pipeline end to end and is safe
to run twice."""

import importlib.util
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.application_records.models import ApplicationRecord
from app.config.settings import get_settings
from app.flights.normalization.models import Flight
from app.jobs.models import Job
from app.organizations.models import Organization
from app.properties.models import PropertyBoundary
from app.users.models import OrganizationMember, OrganizationRole, User
from tests.integration.conftest import requires_database

pytestmark = requires_database

_SCRIPT = Path(__file__).parent.parent.parent / "scripts" / "seed_demo_data.py"
_spec = importlib.util.spec_from_file_location("seed_demo_data", _SCRIPT)
seed_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(seed_module)  # type: ignore[union-attr]


async def _owner_query(statement):
    engine = create_async_engine(get_settings().migrations_database_url)
    try:
        async with async_sessionmaker(engine)() as session:
            return list((await session.execute(statement)).scalars().all())
    finally:
        await engine.dispose()


async def _make_org() -> tuple[uuid.UUID, uuid.UUID]:
    engine = create_async_engine(get_settings().migrations_database_url)
    org_id, user_id = uuid.uuid4(), uuid.uuid4()
    try:
        async with async_sessionmaker(engine)() as session, session.begin():
            session.add(Organization(id=org_id, name="Demo", slug=f"demo-{org_id.hex[:8]}"))
            session.add(User(id=user_id, email=f"{user_id.hex[:8]}@example.com"))
            await session.flush()
            session.add(
                OrganizationMember(organization_id=org_id, user_id=user_id, role=OrganizationRole.OWNER)
            )
    finally:
        await engine.dispose()
    return org_id, user_id


async def test_seed_builds_four_demo_jobs_through_the_real_pipeline() -> None:
    org_id, user_id = await _make_org()
    jobs = seed_module.demo_jobs(seed_module.DJI_FIXTURES)

    synthetic_flight_count = len(jobs[3].files)
    assert synthetic_flight_count > 1

    report = await seed_module.seed_demo(organization_id=org_id, user_id=user_id, jobs=jobs)

    assert len(report.jobs_created) == 4
    assert report.flights_failed == []
    assert report.flights_processed == 3 + 1 + 1 + synthetic_flight_count
    assert report.records_created == 4

    flights = await _owner_query(select(Flight).where(Flight.organization_id == org_id))
    assert {f.source_format.value for f in flights} == {"dji_kml", "xag_kml"}
    assert all(f.parser_version == "2" for f in flights)

    # XAG and synthetic-mission jobs get a property boundary derived from the
    # flight; the Dutch synthetic job gets its parcel imported.
    boundaries = await _owner_query(
        select(PropertyBoundary).where(PropertyBoundary.organization_id == org_id)
    )
    assert sorted(b.source_type.value for b in boundaries) == [
        "derived_from_flight", "derived_from_flight", "imported",
    ]
    drone_names = {name for name, _ in seed_module.DEMO_DRONES}
    synthetic = [
        f for f in flights
        if (f.source_specific_data or {}).get("dji", {}).get("Aircraft Name") in drone_names
    ]
    assert len(synthetic) == synthetic_flight_count
    # The Dutch job is flown by two drones (ADR 0018).
    assert {f.aircraft_identifier for f in synthetic} == {serial for _, serial in seed_module.DEMO_DRONES}

    records = await _owner_query(select(ApplicationRecord).where(ApplicationRecord.organization_id == org_id))
    complete = [r for r in records if r.authorisation_number == "DEMO-00000"]
    assert len(complete) == 1
    assert complete[0].application_date is not None  # synthetic file has real timestamps
    # The real exports leave regulatory fields empty: nothing invented.
    assert all(r.parcel_reference is None for r in records if r not in complete)

    # Second run: nothing duplicated.
    again = await seed_module.seed_demo(organization_id=org_id, user_id=user_id, jobs=jobs)
    assert again.jobs_created == []
    assert len(again.jobs_skipped) == 4
    assert len(await _owner_query(select(Job).where(Job.organization_id == org_id))) == 4


def test_load_kml_files_reads_a_directory_and_a_zip(tmp_path: Path) -> None:
    import zipfile

    from_dir = seed_module.load_kml_files(seed_module.DJI_FIXTURES)
    assert len(from_dir) == 3
    assert all(name.endswith(".kml") for name, _ in from_dir)

    archive = tmp_path / "logs.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        for name, content in from_dir:
            zf.writestr(name, content)
        zf.writestr("readme.txt", b"ignored")
    from_zip = seed_module.load_kml_files(archive)
    assert [name for name, _ in from_zip] == [name for name, _ in from_dir]
