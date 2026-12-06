"""Fill a development organization with a realistic demo dossier.

For showing the platform to an operator or a partner: four customers,
four properties and four jobs, built from real DJI Agras and XAG exports
plus synthetic files (one mission file, and generated DJI flights over a
Dutch parcel - scripts/synthetic_flights.py), each run through the real pipeline (object storage,
processing run, parser, normalization, coverage, provenance) and each with
an Application record prefilled from its flights. Nothing here is faked
downstream of the source files; what the platform cannot know (crop, parcel
reference, authorisation number) stays empty, except in the one job that
demonstrates a completely filled-in record with clearly marked demo values.

Prerequisites: `docker compose up -d`, migrations applied, and an
organization + membership from scripts/seed_dev_org.py.

Usage:
    uv run python scripts/seed_demo_data.py --org-slug demo --user-id <uuid>
    # all 19 DJI demo flights instead of the 3 in fixtures/:
    uv run python scripts/seed_demo_data.py --org-slug demo --user-id <uuid> \\
        --dji-source "C:/Users/.../T50 data/Demo DJI Flight Logs.zip"
    # the Dutch synthetic job over a real BRP parcel instead of the
    # illustrative one (first parcel in the file; see
    # scripts/generate_synthetic_flights.py brp):
    uv run python scripts/seed_demo_data.py --org-slug demo --user-id <uuid> \\
        --parcels percelen.geojson

Safe to run twice: a job whose reference already exists is skipped, never
duplicated or overwritten.
"""

import argparse
import asyncio
import io
import json
import sys
import uuid
import zipfile
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from geoalchemy2.shape import to_shape
from shapely.geometry import Polygon, mapping
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.application_records import service as record_service
from app.application_records.models import DoseUnit, TypeOfUse
from app.application_records.prefill import propose_from_flights
from app.audit.service import record_audit_event
from app.config.settings import get_settings
from app.customers.models import Customer
from app.flights.ingestion import service as ingestion_service
from app.flights.ingestion.models import FlightSourceFile
from app.flights.normalization.models import Flight
from app.jobs.models import Job
from app.organizations.models import Organization
from app.processing import service as processing_service
from app.processing.tasks import _run_flight_parse
from app.properties import service as boundary_service
from app.properties.models import Property, PropertyBoundarySource
from app.shared.db import engine as shared_engine
from app.shared.db import tenant_session
from app.shared.storage import StorageService

sys.path.insert(0, str(Path(__file__).resolve().parent))
import synthetic_flights  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DJI_FIXTURES = REPO_ROOT / "fixtures" / "dji-agras" / "agms-demo"
XAG_FIXTURE = REPO_ROOT / "fixtures" / "xag" / "xag_demo_export.kml"
SYNTHETIC_FIXTURE = REPO_ROOT / "backend" / "tests" / "fixtures" / "dji" / "sample_agras_mission.kml"
ILLUSTRATIVE_PARCEL = REPO_ROOT / "fixtures" / "synthetic" / "illustratief_perceel_dronten.geojson"

# Every name starts with "Demo" so demo records can never be mistaken for a
# real customer in the same organization.
DEMO_REFERENCE_PREFIX = "DEMO"
# The synthetic Dutch job is flown by two drones; "SYNTH" marks both.
DEMO_DRONES = (
    ("SYNTH Agras T50-01", "SYNTH00000000000T501"),
    ("SYNTH Agras T50-02", "SYNTH00000000000T502"),
)


@dataclass
class DemoJob:
    reference: str
    customer: str
    property_name: str
    service: str
    planned_date: date
    files: list[tuple[str, bytes]] = field(default_factory=list)
    derive_boundary_from_flight: bool = False
    # A boundary imported as-is (a parcel registry export), set before the
    # flights are processed - the operator's normal order of work.
    imported_boundary: Polygon | None = None
    complete_record: bool = False


def load_kml_files(source: Path) -> list[tuple[str, bytes]]:
    """KML files from a directory or a .zip, with their original names (DJI
    puts the flight timestamp in the name). Only *.kml entries are read."""
    if source.is_dir():
        return [(p.name, p.read_bytes()) for p in sorted(source.glob("*.kml"))]
    if source.suffix.lower() == ".zip":
        with zipfile.ZipFile(source) as archive:
            names = sorted(n for n in archive.namelist() if n.lower().endswith(".kml") and "/" not in n)
            return [(name, archive.read(name)) for name in names]
    return [(source.name, source.read_bytes())]


def synthetic_dutch_job(parcels_geojson: dict) -> DemoJob:
    """Generated DJI flights over the first parcel in the file, with that
    parcel imported as the property boundary. Every file is marked synthetic
    (scripts/synthetic_flights.py)."""
    parcel, props = synthetic_flights.parcels_from_geojson(parcels_geojson)[0]
    start = datetime(2026, 5, 12, 8, 30, tzinfo=synthetic_flights.ZoneInfo("Europe/Amsterdam"))
    plan = synthetic_flights.SprayPlan()
    job = synthetic_flights.plan_job(parcel, plan=plan, start=start, seed=1)
    # Two drones, one pilot (DJI Multi-Aircraft Control, ADR 0018): every
    # second flight goes to the second drone, taking off two minutes after
    # the first drone's flight before it - so the job page shows two
    # aircraft and their overlapping flights.
    files = []
    previous_start = start
    for flight in job.flights:
        record_id = f"R{9_000_000_000 + flight.index}"
        name_and_serial = DEMO_DRONES[(flight.index - 1) % len(DEMO_DRONES)]
        if flight.index % 2 == 0:
            flight = replace(flight, started_at=previous_start + timedelta(minutes=2))
        previous_start = flight.started_at
        aircraft_name, serial = name_and_serial
        name = synthetic_flights.dji_agms_filename(
            flight, record_id, filename_tz="Asia/Shanghai", aircraft_name=aircraft_name
        )
        kml = synthetic_flights.dji_agms_kml(
            flight, plan, record_id=record_id, aircraft_name=aircraft_name, serial=serial
        )
        files.append((name, kml))
    label = str(props.get("naam") or props.get("gewas") or "BRP-perceel")
    return DemoJob(
        reference=f"{DEMO_REFERENCE_PREFIX} · Nederlands perceel, synthetische DJI-vluchten",
        customer="Demo: Maatschap Polderzicht",
        property_name=f"Demo: {label}",
        service="Gewasbescherming, spuitdrone",
        planned_date=start.date(),
        files=files,
        imported_boundary=parcel,
    )


def demo_jobs(dji_source: Path, parcels: Path = ILLUSTRATIVE_PARCEL) -> list[DemoJob]:
    return [
        DemoJob(
            reference=f"{DEMO_REFERENCE_PREFIX} · DJI Agras, echte export (Iowa, okt 2025)",
            customer="Demo: Akkerbouwbedrijf De Vries",
            property_name="Demo: perceel Iowa (AcreConnect-demoset)",
            service="Gewasbescherming, spuitdrone",
            planned_date=date(2025, 10, 1),
            files=load_kml_files(dji_source),
        ),
        DemoJob(
            reference=f"{DEMO_REFERENCE_PREFIX} · XAG perceelklus, echte export (Wyoming, sep 2025)",
            customer="Demo: Azienda Agricola Colle Verde",
            property_name="Demo: PennyDayHP1",
            service="Gewasbescherming, spuitdrone",
            planned_date=date(2025, 9, 2),
            files=[(XAG_FIXTURE.name, XAG_FIXTURE.read_bytes())],
            derive_boundary_from_flight=True,
        ),
        DemoJob(
            reference=f"{DEMO_REFERENCE_PREFIX} · Volledig ingevulde registratie (synthetisch)",
            customer="Demo: Ferme des Coteaux",
            property_name="Demo: wijngaard op helling",
            service="Gewasbescherming, spuitdrone",
            planned_date=date(2026, 6, 1),
            files=[(SYNTHETIC_FIXTURE.name, SYNTHETIC_FIXTURE.read_bytes())],
            derive_boundary_from_flight=True,
            complete_record=True,
        ),
        synthetic_dutch_job(json.loads(parcels.read_text(encoding="utf-8"))),
    ]


# Clearly fictional values for the one record that shows a complete
# registration. "DEMO" in every code so none can pass for a real one.
COMPLETE_RECORD_VALUES = {
    "authorisation_number": "DEMO-00000",
    "parcel_reference": "DEMO-PERCEEL-001",
    "crop_name": "Wijnstok (demo)",
    "crop_eppo_code": "VITVI",
    "growth_stage_bbch": "57",
    "dose_value": Decimal("1.0"),
    "dose_unit": DoseUnit.LITRES_PER_HECTARE,
}


@dataclass
class SeedReport:
    jobs_created: list[str] = field(default_factory=list)
    jobs_skipped: list[str] = field(default_factory=list)
    flights_processed: int = 0
    flights_failed: list[str] = field(default_factory=list)
    records_created: int = 0


async def _upload_and_process(
    *, organization_id: uuid.UUID, user_id: uuid.UUID, job_id: uuid.UUID, filename: str, content: bytes
) -> bool:
    """The same steps as POST /flights/upload, then the processing task run
    inline instead of through Celery. Returns whether a Flight came out."""
    ingestion_service.validate_upload(filename=filename, size_bytes=len(content), content_head=content[:64])
    storage = StorageService()
    key = storage.generate_storage_key(
        organization_id=organization_id, category="flight-sources", filename=filename
    )
    storage.upload(
        key=key, fileobj=io.BytesIO(content), content_type=ingestion_service.guess_content_type(filename)
    )

    async with tenant_session(organization_id, user_id) as session:
        source_file = FlightSourceFile(
            organization_id=organization_id,
            job_id=job_id,
            uploader_id=user_id,
            original_filename=filename,
            mime_type=ingestion_service.guess_content_type(filename),
            size_bytes=len(content),
            sha256_checksum=ingestion_service.compute_sha256(content),
            storage_key=key,
        )
        session.add(source_file)
        await session.flush()
        run = await processing_service.create_processing_run(
            session,
            organization_id=organization_id,
            task_type="flight_parse",
            source_file_id=source_file.id,
            job_id=job_id,
        )
        run_id = run.id

    await _run_flight_parse(run_id, organization_id)

    async with tenant_session(organization_id, user_id) as session:
        run = await processing_service.get_processing_run(session, run_id)
        return run is not None and run.status.value == "succeeded"


async def seed_demo(
    *, organization_id: uuid.UUID, user_id: uuid.UUID, jobs: list[DemoJob]
) -> SeedReport:
    report = SeedReport()
    for demo in jobs:
        async with tenant_session(organization_id, user_id) as session:
            existing = (
                await session.execute(select(Job.id).where(Job.reference == demo.reference))
            ).scalar_one_or_none()
            if existing is not None:
                report.jobs_skipped.append(demo.reference)
                continue

            customer = Customer(organization_id=organization_id, name=demo.customer)
            prop = Property(organization_id=organization_id, name=demo.property_name)
            session.add_all([customer, prop])
            await session.flush()
            job = Job(
                organization_id=organization_id,
                reference=demo.reference,
                customer_id=customer.id,
                property_id=prop.id,
                planned_date=demo.planned_date,
                service_requested=demo.service,
                notes="Demodossier, aangemaakt door scripts/seed_demo_data.py.",
            )
            session.add(job)
            await session.flush()
            job_id, property_id = job.id, prop.id
            if demo.imported_boundary is not None:
                await boundary_service.create_boundary_version(
                    session,
                    organization_id=organization_id,
                    property_id=property_id,
                    geometry_wgs84=boundary_service.parse_boundary_geometry(
                        mapping(demo.imported_boundary)
                    ),
                    source_type=PropertyBoundarySource.IMPORTED,
                    created_by_user_id=user_id,
                )
            await record_audit_event(
                session,
                organization_id=organization_id,
                actor_user_id=user_id,
                event_type="demo_data.job_seeded",
                entity_type="job",
                entity_id=job_id,
                detail={"reference": demo.reference, "file_count": len(demo.files)},
            )

        for filename, content in demo.files:
            processed = await _upload_and_process(
                organization_id=organization_id,
                user_id=user_id,
                job_id=job_id,
                filename=filename,
                content=content,
            )
            if processed:
                report.flights_processed += 1
            else:
                report.flights_failed.append(filename)

        async with tenant_session(organization_id, user_id) as session:
            if demo.derive_boundary_from_flight:
                flight = (
                    await session.execute(
                        select(Flight).where(
                            Flight.job_id == job_id, Flight.field_boundary_geometry.is_not(None)
                        )
                    )
                ).scalars().first()
                if flight is not None:
                    await boundary_service.create_boundary_version(
                        session,
                        organization_id=organization_id,
                        property_id=property_id,
                        geometry_wgs84=boundary_service.parse_boundary_geometry(
                            mapping(to_shape(flight.field_boundary_geometry))
                        ),
                        source_type=PropertyBoundarySource.DERIVED_FROM_FLIGHT,
                        created_by_user_id=user_id,
                        source_flight_id=flight.id,
                    )

            organization = await session.get(Organization, organization_id)
            time_zone = organization.time_zone if organization is not None else "Europe/Amsterdam"
            facts = await record_service.load_application_flight_facts(session, job_id)
            parcel = await record_service.load_parcel_area_facts(session, await session.get(Job, job_id))
            await record_service.create_record(
                session,
                organization_id=organization_id,
                user_id=user_id,
                job_id=job_id,
                type_of_use=TypeOfUse.SURFACE_AREA,
                explicit_values=dict(COMPLETE_RECORD_VALUES) if demo.complete_record else {},
                prefill=propose_from_flights(facts, time_zone=time_zone, parcel=parcel),
                time_zone=time_zone,
            )
            report.records_created += 1

        report.jobs_created.append(demo.reference)
    return report


async def _resolve_organization(slug: str) -> uuid.UUID:
    """The organization itself is looked up with the owner role, the same
    way scripts/seed_dev_org.py provisions it (organizations has no SELECT
    path for app_user outside a request context)."""
    engine = create_async_engine(get_settings().migrations_database_url)
    try:
        async with async_sessionmaker(engine)() as session:
            org_id = (
                await session.execute(select(Organization.id).where(Organization.slug == slug))
            ).scalar_one_or_none()
    finally:
        await engine.dispose()
    if org_id is None:
        raise SystemExit(f"No organization with slug {slug!r}. Run scripts/seed_dev_org.py first.")
    return org_id


async def _main(args: argparse.Namespace) -> None:
    organization_id = await _resolve_organization(args.org_slug)
    report = await seed_demo(
        organization_id=organization_id,
        user_id=args.user_id,
        jobs=demo_jobs(Path(args.dji_source), Path(args.parcels)),
    )
    await shared_engine.dispose()
    for reference in report.jobs_created:
        print(f"Created: {reference}")
    for reference in report.jobs_skipped:
        print(f"Skipped (already exists): {reference}")
    print(f"Flights processed: {report.flights_processed}; application records: {report.records_created}")
    for filename in report.flights_failed:
        print(f"Processing failed: {filename} - see its processing run on the job page")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--org-slug", default="demo", help="Organization created by seed_dev_org.py")
    parser.add_argument("--user-id", required=True, type=uuid.UUID, help="Member of that organization")
    parser.add_argument(
        "--dji-source",
        default=str(DJI_FIXTURES),
        help="Directory or .zip with DJI Agras KMLs (default: the 3 in fixtures/)",
    )
    parser.add_argument(
        "--parcels",
        default=str(ILLUSTRATIVE_PARCEL),
        help="GeoJSON parcel for the synthetic Dutch job "
        "(default: an illustrative shape, not BRP data)",
    )
    asyncio.run(_main(parser.parse_args()))


if __name__ == "__main__":
    main()
