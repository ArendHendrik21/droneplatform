"""End-to-end flight pipeline against a real database (and MinIO for storage):
upload -> ProcessingRun -> parse -> normalize -> analyze -> persist -> Flight.
Invokes the Celery task's async body directly rather than through the broker -
this is a standard way to test task logic without requiring a running worker
process, while still exercising the exact same code path a worker would run.
"""

import contextlib
import io

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.flights.ingestion import service as ingestion_service
from app.flights.ingestion.models import FlightSourceFile, SourceFormat
from app.flights.normalization import linking
from app.flights.normalization.models import Flight, FlightTrackPoint, FlightValueProvenance
from app.jobs.models import Job
from app.processing import service as processing_service
from app.processing.models import FlightProcessingStage, ProcessingRunStatus
from app.processing.tasks import _run_flight_parse
from app.shared.storage import StorageService
from tests.integration.conftest import requires_database, scoped

pytestmark = requires_database


async def test_full_dji_upload_and_processing_flow(
    db_session: AsyncSession, two_organizations, dji_sample_kml_bytes: bytes
) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)

    job = Job(organization_id=org_id, reference="Test job")
    db_session.add(job)
    await db_session.flush()

    storage = StorageService()
    checksum = ingestion_service.compute_sha256(dji_sample_kml_bytes)
    storage_key = storage.generate_storage_key(
        organization_id=org_id, category="flight-sources", filename="mission.kml"
    )
    storage.upload(
        key=storage_key,
        fileobj=io.BytesIO(dji_sample_kml_bytes),
        content_type="application/vnd.google-earth.kml+xml",
    )

    source_file = FlightSourceFile(
        organization_id=org_id,
        job_id=job.id,
        uploader_id=user_id,
        original_filename="mission.kml",
        mime_type="application/vnd.google-earth.kml+xml",
        size_bytes=len(dji_sample_kml_bytes),
        sha256_checksum=checksum,
        storage_key=storage_key,
    )
    db_session.add(source_file)
    await db_session.flush()

    run = await processing_service.create_processing_run(
        db_session,
        organization_id=org_id,
        task_type="flight_parse",
        source_file_id=source_file.id,
        job_id=job.id,
    )
    await db_session.commit()

    await _run_flight_parse(run.id, org_id)

    await scoped(db_session, organization_id=org_id, user_id=user_id)
    completed_run = await processing_service.get_processing_run(db_session, run.id)
    assert completed_run.status == ProcessingRunStatus.SUCCEEDED
    assert completed_run.stage == FlightProcessingStage.READY
    assert completed_run.parser_version == "2"

    flight_id = await linking.get_flight_id_for_primary_source_file(
        db_session, source_file_id=source_file.id
    )
    flight = await db_session.get(Flight, flight_id)
    assert flight.aircraft_manufacturer == "DJI"
    assert flight.result_dataset_version == 1
    assert flight.processing_run_id == run.id
    assert flight.field_area_m2 is not None  # field boundary was present in the fixture

    # FlightSourceFile.source_format starts UNKNOWN at upload time and must be
    # updated to the actually-detected format once parsing succeeds.
    await db_session.refresh(source_file)
    assert source_file.source_format == SourceFormat.DJI_KML

    provenance_rows = (
        await db_session.execute(
            select(FlightValueProvenance).where(FlightValueProvenance.flight_id == flight.id)
        )
    ).scalars().all()
    assert any(p.derivation_type.value == "source" for p in provenance_rows)
    assert any(p.derivation_type.value == "calculated" for p in provenance_rows)

    # The DJI fixture's gx:Track has 4 real, timestamped, altitude-bearing
    # observations - these must now be preserved, not silently dropped.
    track_points = (
        await db_session.execute(
            select(FlightTrackPoint)
            .where(FlightTrackPoint.flight_id == flight.id)
            .order_by(FlightTrackPoint.sequence_index)
        )
    ).scalars().all()
    assert len(track_points) == 4
    assert [p.sequence_index for p in track_points] == [0, 1, 2, 3]
    assert all(p.altitude_m == 30.0 for p in track_points)
    assert track_points[-1].recorded_at > track_points[0].recorded_at


async def test_reprocessing_replaces_track_points_and_provenance_rather_than_duplicating(
    db_session: AsyncSession, two_organizations, dji_sample_kml_bytes: bytes
) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)

    job = Job(organization_id=org_id, reference="Reprocess test job")
    db_session.add(job)
    await db_session.flush()

    storage = StorageService()
    checksum = ingestion_service.compute_sha256(dji_sample_kml_bytes)
    storage_key = storage.generate_storage_key(
        organization_id=org_id, category="flight-sources", filename="mission.kml"
    )
    storage.upload(
        key=storage_key,
        fileobj=io.BytesIO(dji_sample_kml_bytes),
        content_type="application/vnd.google-earth.kml+xml",
    )
    source_file = FlightSourceFile(
        organization_id=org_id, job_id=job.id, uploader_id=user_id,
        original_filename="mission.kml", mime_type="application/vnd.google-earth.kml+xml",
        size_bytes=len(dji_sample_kml_bytes), sha256_checksum=checksum, storage_key=storage_key,
    )
    db_session.add(source_file)
    await db_session.flush()

    first_run = await processing_service.create_processing_run(
        db_session, organization_id=org_id, task_type="flight_parse",
        source_file_id=source_file.id, job_id=job.id,
    )
    await db_session.commit()
    await _run_flight_parse(first_run.id, org_id)

    # Reprocessing (FLIGHT_DATA_SPEC.md §17): a second ProcessingRun against
    # the same, unchanged FlightSourceFile - never a new FlightSourceFile.
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    second_run = await processing_service.create_processing_run(
        db_session, organization_id=org_id, task_type="flight_parse",
        source_file_id=source_file.id, job_id=job.id,
    )
    await db_session.commit()
    await _run_flight_parse(second_run.id, org_id)

    await scoped(db_session, organization_id=org_id, user_id=user_id)
    flight_id = await linking.get_flight_id_for_primary_source_file(
        db_session, source_file_id=source_file.id
    )
    flight = await db_session.get(Flight, flight_id)
    assert flight.result_dataset_version == 2
    assert flight.processing_run_id == second_run.id

    track_points = (
        await db_session.execute(select(FlightTrackPoint).where(FlightTrackPoint.flight_id == flight.id))
    ).scalars().all()
    assert len(track_points) == 4  # not 8 - old points were replaced, not accumulated

    provenance_rows = (
        await db_session.execute(
            select(FlightValueProvenance).where(FlightValueProvenance.flight_id == flight.id)
        )
    ).scalars().all()
    assert len({p.field_name for p in provenance_rows}) == len(provenance_rows)  # no duplicate fields


async def test_processing_failure_does_not_mark_run_as_succeeded(
    db_session: AsyncSession, two_organizations
) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)

    job = Job(organization_id=org_id, reference="Test job 2")
    db_session.add(job)
    await db_session.flush()

    # No FlightSourceFile is ever created for this run, and source_file_id is
    # left unset (it's nullable - the FK requires either NULL or a real row,
    # never a dangling id) to exercise the task's own "missing source file"
    # guard (tasks.py `run.source_file_id is None`) rather than the DB's FK
    # constraint, which would otherwise reject the run at insert time.
    run = await processing_service.create_processing_run(
        db_session,
        organization_id=org_id,
        task_type="flight_parse",
        job_id=job.id,
    )
    await db_session.commit()

    with contextlib.suppress(Exception):
        # The failure path is what we're asserting on below, not this raise.
        await _run_flight_parse(run.id, org_id)

    await scoped(db_session, organization_id=org_id, user_id=user_id)
    failed_run = await processing_service.get_processing_run(db_session, run.id)
    assert failed_run.status != ProcessingRunStatus.SUCCEEDED


async def test_organization_b_cannot_see_organization_as_track_points(
    db_session: AsyncSession, two_organizations, dji_sample_kml_bytes: bytes
) -> None:
    """RLS must hold for flight_track_points exactly like every other
    organization-owned table (ARCHITECTURE.md §13, TESTING.md §9) - proven
    here at the database level, not just by trusting it shares the same
    apply_standard_tenant_rls() call as the rest.
    """
    org_a_id, org_b_id = two_organizations["org_a_id"], two_organizations["org_b_id"]
    await scoped(db_session, organization_id=org_a_id, user_id=two_organizations["user_a_id"])

    job = Job(organization_id=org_a_id, reference="RLS test job")
    db_session.add(job)
    await db_session.flush()

    storage = StorageService()
    checksum = ingestion_service.compute_sha256(dji_sample_kml_bytes)
    storage_key = storage.generate_storage_key(
        organization_id=org_a_id, category="flight-sources", filename="mission.kml"
    )
    storage.upload(
        key=storage_key,
        fileobj=io.BytesIO(dji_sample_kml_bytes),
        content_type="application/vnd.google-earth.kml+xml",
    )
    source_file = FlightSourceFile(
        organization_id=org_a_id, job_id=job.id, uploader_id=two_organizations["user_a_id"],
        original_filename="mission.kml", mime_type="application/vnd.google-earth.kml+xml",
        size_bytes=len(dji_sample_kml_bytes), sha256_checksum=checksum, storage_key=storage_key,
    )
    db_session.add(source_file)
    await db_session.flush()

    run = await processing_service.create_processing_run(
        db_session, organization_id=org_a_id, task_type="flight_parse",
        source_file_id=source_file.id, job_id=job.id,
    )
    await db_session.commit()
    await _run_flight_parse(run.id, org_a_id)

    await scoped(db_session, organization_id=org_a_id, user_id=two_organizations["user_a_id"])
    own_points = (await db_session.execute(select(FlightTrackPoint))).scalars().all()
    assert len(own_points) == 4

    await scoped(db_session, organization_id=org_b_id, user_id=two_organizations["user_b_id"])
    other_orgs_points = (await db_session.execute(select(FlightTrackPoint))).scalars().all()
    assert other_orgs_points == []
