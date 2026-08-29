"""FlightSourceFile.source_format starts UNKNOWN at upload time (the real
format is only known once detection/parsing succeeds) and must be updated to
the actually-detected format for every supported source - both the primary
(KML/KMZ) path and the enrichment (XLSX) path.
"""

import io
import zipfile

from sqlalchemy.ext.asyncio import AsyncSession

from app.flights.ingestion import service as ingestion_service
from app.flights.ingestion.models import FlightSourceFile, SourceFormat
from app.jobs.models import Job
from app.processing import service as processing_service
from app.processing.tasks import _run_flight_parse
from app.shared.storage import StorageService
from tests.integration.conftest import requires_database, scoped

pytestmark = requires_database


async def _upload_and_process(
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
    assert source_file.source_format == SourceFormat.UNKNOWN  # true immediately after upload

    run = await processing_service.create_processing_run(
        db_session, organization_id=org_id, task_type="flight_parse",
        source_file_id=source_file.id, job_id=job_id,
    )
    await db_session.commit()
    await _run_flight_parse(run.id, org_id)

    await scoped(db_session, organization_id=org_id, user_id=user_id)
    await db_session.refresh(source_file)
    return source_file


def _make_kmz(kml_bytes: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("doc.kml", kml_bytes)
    return buf.getvalue()


async def test_dji_kml_upload_sets_detected_source_format(
    db_session: AsyncSession, two_organizations, dji_sample_kml_bytes: bytes
) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    job = Job(organization_id=org_id, reference="Source format - DJI KML")
    db_session.add(job)
    await db_session.flush()

    source_file = await _upload_and_process(
        db_session, org_id=org_id, user_id=user_id, job_id=job.id,
        filename="mission.kml", content=dji_sample_kml_bytes,
        content_type="application/vnd.google-earth.kml+xml",
    )
    assert source_file.source_format == SourceFormat.DJI_KML


async def test_dji_kmz_upload_sets_detected_source_format(
    db_session: AsyncSession, two_organizations, dji_sample_kml_bytes: bytes
) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    job = Job(organization_id=org_id, reference="Source format - DJI KMZ")
    db_session.add(job)
    await db_session.flush()

    source_file = await _upload_and_process(
        db_session, org_id=org_id, user_id=user_id, job_id=job.id,
        filename="mission.kmz", content=_make_kmz(dji_sample_kml_bytes),
        content_type="application/vnd.google-earth.kmz",
    )
    assert source_file.source_format == SourceFormat.DJI_KMZ


async def test_xag_kml_upload_sets_detected_source_format(
    db_session: AsyncSession, two_organizations, xag_sample_kml_bytes: bytes
) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    job = Job(organization_id=org_id, reference="Source format - XAG KML")
    db_session.add(job)
    await db_session.flush()

    source_file = await _upload_and_process(
        db_session, org_id=org_id, user_id=user_id, job_id=job.id,
        filename="mission.kml", content=xag_sample_kml_bytes,
        content_type="application/vnd.google-earth.kml+xml",
    )
    assert source_file.source_format == SourceFormat.XAG_KML


async def test_xag_kmz_upload_sets_detected_source_format(
    db_session: AsyncSession, two_organizations, xag_sample_kml_bytes: bytes
) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    job = Job(organization_id=org_id, reference="Source format - XAG KMZ")
    db_session.add(job)
    await db_session.flush()

    source_file = await _upload_and_process(
        db_session, org_id=org_id, user_id=user_id, job_id=job.id,
        filename="mission.kmz", content=_make_kmz(xag_sample_kml_bytes),
        content_type="application/vnd.google-earth.kmz",
    )
    assert source_file.source_format == SourceFormat.XAG_KMZ


async def test_dji_xlsx_upload_sets_detected_source_format(
    db_session: AsyncSession, two_organizations, dji_sample_xlsx_bytes: bytes
) -> None:
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    job = Job(organization_id=org_id, reference="Source format - DJI XLSX")
    db_session.add(job)
    await db_session.flush()

    source_file = await _upload_and_process(
        db_session, org_id=org_id, user_id=user_id, job_id=job.id,
        filename="flight_record.xlsx", content=dji_sample_xlsx_bytes,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    assert source_file.source_format == SourceFormat.DJI_XLSX


async def test_failed_parse_leaves_source_format_unknown(
    db_session: AsyncSession, two_organizations
) -> None:
    """A file that fails to parse never had its format genuinely determined -
    source_format must stay UNKNOWN, not be guessed."""
    org_id, user_id = two_organizations["org_a_id"], two_organizations["user_a_id"]
    await scoped(db_session, organization_id=org_id, user_id=user_id)
    job = Job(organization_id=org_id, reference="Source format - parse failure")
    db_session.add(job)
    await db_session.flush()

    unrecognized_kml = b"""<?xml version="1.0"?>
    <kml xmlns="http://www.opengis.net/kml/2.2">
      <Document><name>Generic export with no vendor markers</name></Document>
    </kml>"""
    source_file = await _upload_and_process(
        db_session, org_id=org_id, user_id=user_id, job_id=job.id,
        filename="mission.kml", content=unrecognized_kml,
        content_type="application/vnd.google-earth.kml+xml",
    )
    assert source_file.source_format == SourceFormat.UNKNOWN
