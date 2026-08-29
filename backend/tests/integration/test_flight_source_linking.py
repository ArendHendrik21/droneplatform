"""Multi-source Flight (ADR 0002): a primary KML defines a Flight, an
enrichment XLSX attaches to it via deterministic time-window matching.
Covers automatic matching, ambiguous matching (surfaced, nothing merged),
manual resolution, and RLS on flight_source_links.
"""

import io

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.flights.ingestion import service as ingestion_service
from app.flights.ingestion.models import FlightSourceFile
from app.flights.normalization import linking
from app.flights.normalization.models import (
    Flight,
    FlightSourceLink,
    FlightSourceMatchStatus,
    FlightSourceRole,
)
from app.jobs.models import Job
from app.processing import service as processing_service
from app.processing.models import FlightProcessingStage, ProcessingRunStatus
from app.processing.tasks import _run_flight_parse
from app.shared.storage import StorageService
from tests.integration.conftest import requires_database, scoped

pytestmark = requires_database


def _make_xlsx(rows: list[dict]) -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    sheet = wb.active
    sheet.title = "flight record"
    columns = [
        "Flight time", "Flight duration(min:sec)", "Task Type",
        "Pliot Name", "Aircraft name", "Battery SN",
    ]
    sheet.append(columns)
    for row in rows:
        sheet.append([row.get(c, "") for c in columns])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def _upload(
    db_session: AsyncSession, *, org_id, user_id, job_id, filename: str, content: bytes, content_type: str
) -> FlightSourceFile:
    storage = StorageService()
    checksum = ingestion_service.compute_sha256(content)
    storage_key = storage.generate_storage_key(
        organization_id=org_id, category="flight-sources", filename=filename
    )
    storage.upload(key=storage_key, fileobj=io.BytesIO(content), content_type=content_type)
    source_file = FlightSourceFile(
        organization_id=org_id, job_id=job_id, uploader_id=user_id,
        original_filename=filename, mime_type=content_type,
        size_bytes=len(content), sha256_checksum=checksum, storage_key=storage_key,
    )
    db_session.add(source_file)
    await db_session.flush()
    return source_file


async def _process(db_session: AsyncSession, *, org_id, job_id, source_file_id) -> None:
    run = await processing_service.create_processing_run(
        db_session, organization_id=org_id, task_type="flight_parse",
        source_file_id=source_file_id, job_id=job_id,
    )
    await db_session.commit()
    await _run_flight_parse(run.id, org_id)


async def test_xlsx_enrichment_matches_kml_flight_by_time_window(
    db_session: AsyncSession, two_organizations, dji_sample_kml_bytes: bytes
) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    job = Job(organization_id=org_id, reference="Multi-source job")
    db_session.add(job)
    await db_session.flush()

    kml_file = await _upload(
        db_session, org_id=org_id, user_id=user_id, job_id=job.id,
        filename="mission.kml", content=dji_sample_kml_bytes,
        content_type="application/vnd.google-earth.kml+xml",
    )
    await _process(db_session, org_id=org_id, job_id=job.id, source_file_id=kml_file.id)

    await scoped(db_session, organization_id=org_id, user_id=user_id)
    flight = (
        await db_session.execute(select(Flight).where(Flight.job_id == job.id))
    ).scalar_one()
    assert flight.pilot_name is None  # nothing enriched yet

    # The DJI fixture's gx:Track spans 2026-06-01T08:00:00Z..08:05:00Z.
    xlsx_content = _make_xlsx(
        [
            {
                "Flight time": "2026-06-01 08:00:00-08:05:00",
                "Flight duration(min:sec)": "05:00",
                "Task Type": "Spraying",
                "Pliot Name": "J. de Vries",
                "Aircraft name": "T40-01",
                "Battery SN": "BSN-TEST-0001",
            }
        ]
    )
    xlsx_file = await _upload(
        db_session, org_id=org_id, user_id=user_id, job_id=job.id,
        filename="flight_record.xlsx", content=xlsx_content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    await _process(db_session, org_id=org_id, job_id=job.id, source_file_id=xlsx_file.id)

    await scoped(db_session, organization_id=org_id, user_id=user_id)
    xlsx_run = (
        await processing_service.list_processing_runs_for_source_file(db_session, xlsx_file.id)
    )[0]
    assert xlsx_run.status == ProcessingRunStatus.SUCCEEDED
    assert xlsx_run.stage == FlightProcessingStage.READY

    await db_session.refresh(flight)
    assert flight.pilot_name == "J. de Vries"
    assert flight.result_dataset_version == 2  # bumped by the enrichment merge

    # The KML and XLSX together represent exactly one canonical flight - the
    # enrichment merge must never create a second Flight row.
    all_flights = (
        await db_session.execute(select(Flight).where(Flight.job_id == job.id))
    ).scalars().all()
    assert len(all_flights) == 1

    links = await linking.list_links_for_flight(db_session, flight_id=flight.id)
    roles = {link.role: link for link in links}
    assert roles[FlightSourceRole.PRIMARY].match_status == FlightSourceMatchStatus.MATCHED
    assert roles[FlightSourceRole.ENRICHMENT].match_status == FlightSourceMatchStatus.MATCHED
    assert roles[FlightSourceRole.ENRICHMENT].match_method == "time_window"
    assert roles[FlightSourceRole.ENRICHMENT].raw_row_data["Battery SN"] == "BSN-TEST-0001"


async def test_ambiguous_match_is_surfaced_not_silently_merged(
    db_session: AsyncSession, two_organizations, dji_sample_kml_bytes: bytes
) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    job = Job(organization_id=org_id, reference="Ambiguous match job")
    db_session.add(job)
    await db_session.flush()

    # A second, distinct KML with the same gx:Track time window as the first
    # fixture - two candidate flights overlapping the same Excel row.
    duplicate_kml = dji_sample_kml_bytes.replace(b"1AB2C3D4E5F6", b"999888777666")
    for filename, content in [("mission_a.kml", dji_sample_kml_bytes), ("mission_b.kml", duplicate_kml)]:
        source = await _upload(
            db_session, org_id=org_id, user_id=user_id, job_id=job.id,
            filename=filename, content=content, content_type="application/vnd.google-earth.kml+xml",
        )
        await _process(db_session, org_id=org_id, job_id=job.id, source_file_id=source.id)
        await scoped(db_session, organization_id=org_id, user_id=user_id)

    flights = (await db_session.execute(select(Flight).where(Flight.job_id == job.id))).scalars().all()
    assert len(flights) == 2

    xlsx_content = _make_xlsx(
        [
            {
                "Flight time": "2026-06-01 08:00:00-08:05:00",
                "Task Type": "Spraying",
                "Pliot Name": "Ambiguous Case",
            }
        ]
    )
    xlsx_file = await _upload(
        db_session, org_id=org_id, user_id=user_id, job_id=job.id,
        filename="flight_record.xlsx", content=xlsx_content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    await _process(db_session, org_id=org_id, job_id=job.id, source_file_id=xlsx_file.id)

    await scoped(db_session, organization_id=org_id, user_id=user_id)
    xlsx_run = (
        await processing_service.list_processing_runs_for_source_file(db_session, xlsx_file.id)
    )[0]
    assert xlsx_run.status == ProcessingRunStatus.FAILED
    assert xlsx_run.stage == FlightProcessingStage.MATCHING_FAILED

    [link] = await linking.list_links_for_source_file(db_session, source_file_id=xlsx_file.id)
    assert link.match_status == FlightSourceMatchStatus.AMBIGUOUS
    assert link.flight_id is None
    assert len(link.match_candidate_flight_ids) == 2

    for flight in flights:
        await db_session.refresh(flight)
        assert flight.pilot_name is None  # nothing was merged into either candidate


async def test_reprocessing_unchanged_enrichment_file_does_not_spuriously_bump_version(
    db_session: AsyncSession, two_organizations, dji_sample_kml_bytes: bytes
) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    job = Job(organization_id=org_id, reference="Idempotent reprocess job")
    db_session.add(job)
    await db_session.flush()

    kml_file = await _upload(
        db_session, org_id=org_id, user_id=user_id, job_id=job.id,
        filename="mission.kml", content=dji_sample_kml_bytes,
        content_type="application/vnd.google-earth.kml+xml",
    )
    await _process(db_session, org_id=org_id, job_id=job.id, source_file_id=kml_file.id)
    await scoped(db_session, organization_id=org_id, user_id=user_id)

    xlsx_content = _make_xlsx(
        [
            {
                "Flight time": "2026-06-01 08:00:00-08:05:00",
                "Task Type": "Spraying",
                "Pliot Name": "J. de Vries",
                "Aircraft name": "T40-01",
                "Battery SN": "BSN-TEST-0001",
            }
        ]
    )
    xlsx_file = await _upload(
        db_session, org_id=org_id, user_id=user_id, job_id=job.id,
        filename="flight_record.xlsx", content=xlsx_content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    await _process(db_session, org_id=org_id, job_id=job.id, source_file_id=xlsx_file.id)

    await scoped(db_session, organization_id=org_id, user_id=user_id)
    flight = (await db_session.execute(select(Flight).where(Flight.job_id == job.id))).scalar_one()
    assert flight.result_dataset_version == 2

    # Reprocess the exact same, unchanged Excel content again - nothing new
    # to merge (pilot_name/task_type already filled, battery/nickname
    # identical), so the version must not bump a second time.
    await _process(db_session, org_id=org_id, job_id=job.id, source_file_id=xlsx_file.id)

    await scoped(db_session, organization_id=org_id, user_id=user_id)
    await db_session.refresh(flight)
    assert flight.result_dataset_version == 2


async def test_empty_enrichment_sheet_fails_rather_than_silently_succeeding(
    db_session: AsyncSession, two_organizations
) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    job = Job(organization_id=org_id, reference="Empty enrichment job")
    db_session.add(job)
    await db_session.flush()

    xlsx_content = _make_xlsx([])  # header row only, no data rows
    xlsx_file = await _upload(
        db_session, org_id=org_id, user_id=user_id, job_id=job.id,
        filename="flight_record.xlsx", content=xlsx_content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    await _process(db_session, org_id=org_id, job_id=job.id, source_file_id=xlsx_file.id)

    await scoped(db_session, organization_id=org_id, user_id=user_id)
    run = (await processing_service.list_processing_runs_for_source_file(db_session, xlsx_file.id))[0]
    assert run.status == ProcessingRunStatus.FAILED
    assert run.stage == FlightProcessingStage.PARSE_FAILED


async def test_organization_b_cannot_see_organization_as_flight_source_links(
    db_session: AsyncSession, two_organizations, dji_sample_kml_bytes: bytes
) -> None:
    org_a_id, org_b_id = two_organizations["org_a_id"], two_organizations["org_b_id"]
    await scoped(db_session, organization_id=org_a_id, user_id=two_organizations["user_a_id"])
    job = Job(organization_id=org_a_id, reference="RLS link test")
    db_session.add(job)
    await db_session.flush()

    source = await _upload(
        db_session, org_id=org_a_id, user_id=two_organizations["user_a_id"], job_id=job.id,
        filename="mission.kml", content=dji_sample_kml_bytes,
        content_type="application/vnd.google-earth.kml+xml",
    )
    await _process(db_session, org_id=org_a_id, job_id=job.id, source_file_id=source.id)

    await scoped(db_session, organization_id=org_a_id, user_id=two_organizations["user_a_id"])
    own_links = (await db_session.execute(select(FlightSourceLink))).scalars().all()
    assert len(own_links) == 1

    await scoped(db_session, organization_id=org_b_id, user_id=two_organizations["user_b_id"])
    other_org_links = (await db_session.execute(select(FlightSourceLink))).scalars().all()
    assert other_org_links == []
