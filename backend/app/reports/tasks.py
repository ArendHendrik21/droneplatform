"""The report_generate ProcessingRun task (ARCHITECTURE.md §17, §23;
docs/adr/0007-customer-report.md): build the frozen snapshot from stored job
data, render the PDF from that snapshot, store the PDF, and freeze the
report row - in that order, so a failure never leaves a half-written report
that looks ready."""

import asyncio
import hashlib
import io
import re
import uuid
from datetime import UTC, datetime

import structlog
from botocore.exceptions import ClientError
from sqlalchemy import select

from app.audit.service import record_audit_event
from app.jobs.models import Job
from app.observations.photos import ObservationPhoto
from app.organizations.models import Organization
from app.processing import service as processing_service
from app.processing.models import ProcessingRunStatus
from app.reports.i18n import use_language
from app.reports.models import CustomerReport, CustomerReportStatus
from app.reports.pdf import render_report_pdf
from app.reports.snapshot import SNAPSHOT_SCHEMA_VERSION, ReportRequest, build_snapshot
from app.shared.db import engine as shared_engine
from app.shared.db import tenant_session
from app.shared.storage import StorageService
from app.worker import celery_app

logger = structlog.get_logger(__name__)


def report_filename(job_reference: str, version: int) -> str:
    """A download name the customer can recognise: letters, digits and dashes
    only, so it is safe in a Content-Disposition header and a storage key."""
    slug = re.sub(r"[^A-Za-z0-9]+", "-", job_reference).strip("-")[:60] or "opdracht"
    return f"behandelrapport-{slug}-v{version}.pdf"


def _snapshot_photo_ids(snapshot: dict) -> list[uuid.UUID]:
    return [
        uuid.UUID(photo["photo_id"])
        for item in snapshot.get("sections", {}).get("observations", {}).get("items", [])
        for photo in item.get("photos", [])
    ]


async def _photo_storage_keys(session, snapshot: dict) -> dict[str, str]:
    """SHA-256 -> storage key for the photos the snapshot names."""
    ids = _snapshot_photo_ids(snapshot)
    if not ids:
        return {}
    rows = (
        await session.execute(
            select(ObservationPhoto.sha256_checksum, ObservationPhoto.storage_key).where(
                ObservationPhoto.id.in_(ids)
            )
        )
    ).all()
    return {sha: key for sha, key in rows}


def _load_photos(storage: StorageService, keys: dict[str, str]) -> dict[str, bytes]:
    """Original bytes, each checked against its SHA-256; one that does not
    match is left out and the PDF names it as not available (docs/adr/0016)."""
    photos = {}
    for sha, key in keys.items():
        try:
            content = storage.download(key=key)
        except ClientError as exc:
            # A missing object is reported in the PDF; any other storage error
            # fails the run, so a report is not made short of photos by accident.
            if exc.response.get("Error", {}).get("Code") not in ("NoSuchKey", "404"):
                raise
            logger.warning("report_photo_missing", sha256=sha)
            continue
        if hashlib.sha256(content).hexdigest() != sha:
            logger.warning("report_photo_checksum_mismatch", sha256=sha)
            continue
        photos[sha] = content
    return photos


async def _run_report_generate(report_id: uuid.UUID, organization_id: uuid.UUID) -> None:
    try:
        async with tenant_session(organization_id) as session:
            report = await session.get(CustomerReport, report_id)
            if report is None:
                raise ValueError(f"CustomerReport {report_id} not found")
            if report.status != CustomerReportStatus.GENERATING:
                logger.info("report_generate_skipped", report_id=str(report_id), status=report.status.value)
                return
            if report.processing_run_id is not None:
                await processing_service.set_run_status(
                    session, report.processing_run_id, ProcessingRunStatus.RUNNING
                )
            job = await session.get(Job, report.job_id)
            organization = await session.get(Organization, organization_id)
            if job is None or organization is None:
                raise ValueError("Job or organization not found for report")
            generated_at = datetime.now(UTC)
            with use_language(report.language):
                snapshot = await build_snapshot(
                    session,
                    job=job,
                    organization=organization,
                    request=ReportRequest(
                        report_id=report.id,
                        version=report.version,
                        excluded_sections=list(report.excluded_sections or []),
                        operator_note=report.operator_note,
                    ),
                    generated_at=generated_at,
                )
            filename = report_filename(job.reference, report.version)
            photo_keys = await _photo_storage_keys(session, snapshot)

        storage = StorageService()
        pdf = render_report_pdf(snapshot, _load_photos(storage, photo_keys))
        digest = hashlib.sha256(pdf).hexdigest()
        key = storage.generate_storage_key(
            organization_id=organization_id, category="reports", filename=filename
        )
        storage.upload(key=key, fileobj=io.BytesIO(pdf), content_type="application/pdf")

        async with tenant_session(organization_id) as session:
            report = await session.get(CustomerReport, report_id)
            report.snapshot = snapshot
            report.snapshot_schema_version = SNAPSHOT_SCHEMA_VERSION
            report.pdf_storage_key = key
            report.pdf_sha256 = digest
            report.pdf_size_bytes = len(pdf)
            report.generated_at = generated_at
            report.status = CustomerReportStatus.READY
            if report.processing_run_id is not None:
                await processing_service.set_run_status(
                    session, report.processing_run_id, ProcessingRunStatus.SUCCEEDED
                )
            await record_audit_event(
                session,
                organization_id=organization_id,
                actor_user_id=None,
                event_type="customer_report.generated",
                entity_type="customer_report",
                entity_id=report_id,
                detail={"job_id": str(report.job_id), "version": report.version, "pdf_sha256": digest},
            )
        logger.info("report_generated", report_id=str(report_id))
    except Exception as exc:  # noqa: BLE001 - every failure is recorded on the report, then re-raised
        logger.exception("report_generate_failed", report_id=str(report_id))
        async with tenant_session(organization_id) as session:
            report = await session.get(CustomerReport, report_id)
            if report is not None and report.snapshot is None:
                report.status = CustomerReportStatus.FAILED
                report.error = {"message": "Het rapport kon niet worden gemaakt.", "type": type(exc).__name__}
                if report.processing_run_id is not None:
                    await processing_service.set_run_status(
                        session,
                        report.processing_run_id,
                        ProcessingRunStatus.FAILED,
                        error={"type": type(exc).__name__},
                    )
        raise


async def _run_and_release_pool(report_id: uuid.UUID, organization_id: uuid.UUID) -> None:
    # Same reason as app.processing.tasks._run_flight_parse_and_release_pool:
    # each Celery task gets a fresh event loop, the engine's pool must not
    # carry connections across loops.
    try:
        await _run_report_generate(report_id, organization_id)
    finally:
        await shared_engine.dispose()


@celery_app.task(name="reports.generate")
def report_generate_task(report_id: str, organization_id: str) -> None:
    asyncio.run(_run_and_release_pool(uuid.UUID(report_id), uuid.UUID(organization_id)))
