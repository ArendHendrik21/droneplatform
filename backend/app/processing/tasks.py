"""The flight-parsing ProcessingRun task (FLIGHT_DATA_SPEC.md §4-§10;
ARCHITECTURE.md §17). Runs the full validate -> identify -> parse -> normalize
-> analyze -> persist pipeline, updating ProcessingRun.stage once per
transaction so status is observable mid-processing, never only at the end.
"""

import asyncio
import uuid
from datetime import UTC, datetime

import structlog
from sqlalchemy import select

from app.audit.service import record_audit_event
from app.flights.ingestion.models import FlightSourceFile
from app.flights.normalization.models import Flight, FlightTrackPoint, FlightValueProvenance
from app.flights.normalization.service import normalize_flight
from app.flights.parsers.base import ParserError
from app.flights.parsers.registry import parse_flight_source
from app.geospatial.coverage import analyze_coverage
from app.processing import service as processing_service
from app.processing.models import FlightProcessingStage, ProcessingRunStatus
from app.shared.db import tenant_session
from app.shared.storage import StorageService
from app.worker import celery_app

logger = structlog.get_logger(__name__)


@celery_app.task(name="flights.parse", bind=True, max_retries=2, default_retry_delay=30)
def flight_parse_task(self, processing_run_id: str, organization_id: str) -> None:
    try:
        asyncio.run(_run_flight_parse(uuid.UUID(processing_run_id), uuid.UUID(organization_id)))
    except _RetryableError as exc:
        raise self.retry(exc=exc.__cause__ or exc) from exc


class _RetryableError(Exception):
    pass


async def _fail(
    organization_id: uuid.UUID, run_id: uuid.UUID, stage: FlightProcessingStage, message: str
) -> None:
    async with tenant_session(organization_id) as session:
        await processing_service.mark_stage(session, run_id, stage, error={"message": message})
        await record_audit_event(
            session,
            organization_id=organization_id,
            actor_user_id=None,
            event_type="flight.processing_failed",
            entity_type="processing_run",
            entity_id=run_id,
            detail={"stage": stage.value, "message": message},
        )
    logger.warning("flight_parse_failed", run_id=str(run_id), stage=stage.value, message=message)


async def _run_flight_parse(run_id: uuid.UUID, organization_id: uuid.UUID) -> None:
    try:
        async with tenant_session(organization_id) as session:
            run = await processing_service.get_processing_run(session, run_id)
            if run is None or run.source_file_id is None:
                raise ValueError(f"ProcessingRun {run_id} missing or has no source_file_id")
            source_file = await session.get(FlightSourceFile, run.source_file_id)
            if source_file is None:
                raise ValueError(f"FlightSourceFile {run.source_file_id} not found")
            job_id = source_file.job_id
            storage_key = source_file.storage_key
            filename = source_file.original_filename
            source_file_id = source_file.id
            await processing_service.mark_stage(session, run_id, FlightProcessingStage.VALIDATING)
    except Exception as exc:
        # A failed worker must never leave a run silently stuck in PENDING
        # (TESTING.md §12) - always resolve to a terminal or retrying state.
        await _maybe_retry_or_fail(
            organization_id, run_id, FlightProcessingStage.VALIDATION_FAILED, str(exc), exc
        )
        return

    storage = StorageService()
    try:
        raw_content = storage.download(key=storage_key)
    except Exception as exc:
        await _maybe_retry_or_fail(
            organization_id, run_id, FlightProcessingStage.VALIDATION_FAILED,
            f"storage download failed: {exc}", exc,
        )
        return

    async with tenant_session(organization_id) as session:
        await processing_service.mark_stage(session, run_id, FlightProcessingStage.IDENTIFIED)
        await processing_service.mark_stage(session, run_id, FlightProcessingStage.PARSING)

    try:
        _source_format, parsed = parse_flight_source(filename, raw_content)
    except ParserError as exc:
        # Malformed/unsupported input is not transient - retrying will not help.
        await _fail(organization_id, run_id, FlightProcessingStage.PARSE_FAILED, str(exc))
        return

    async with tenant_session(organization_id) as session:
        await processing_service.mark_stage(session, run_id, FlightProcessingStage.NORMALIZING)
        await processing_service.mark_stage(session, run_id, FlightProcessingStage.ANALYZING)

    coverage = analyze_coverage(
        route_geometry_wgs84=parsed.route_geometry,
        field_boundary_geometry_wgs84=parsed.field_boundary_geometry,
        swath_width_m=parsed.swath_width_m,
    )
    normalized = normalize_flight(parsed, coverage, source_file_id=source_file_id)

    try:
        async with tenant_session(organization_id) as session:
            existing_flight = (
                await session.execute(select(Flight).where(Flight.source_file_id == source_file_id))
            ).scalar_one_or_none()
            next_version = (existing_flight.result_dataset_version + 1) if existing_flight else 1

            if existing_flight:
                for key, value in normalized.flight_fields.items():
                    setattr(existing_flight, key, value)
                existing_flight.processing_run_id = run_id
                existing_flight.result_dataset_version = next_version
                flight = existing_flight
                await session.execute(
                    FlightValueProvenance.__table__.delete().where(
                        FlightValueProvenance.flight_id == existing_flight.id
                    )
                )
                await session.execute(
                    FlightTrackPoint.__table__.delete().where(
                        FlightTrackPoint.flight_id == existing_flight.id
                    )
                )
            else:
                flight = Flight(
                    organization_id=organization_id,
                    job_id=job_id,
                    source_file_id=source_file_id,
                    processing_run_id=run_id,
                    result_dataset_version=next_version,
                    **normalized.flight_fields,
                )
                session.add(flight)
            await session.flush()

            for rec in normalized.provenance_records:
                session.add(
                    FlightValueProvenance(
                        organization_id=organization_id,
                        flight_id=flight.id,
                        field_name=rec.field_name,
                        source_file_id=rec.source_file_id,
                        source_format=rec.source_format,
                        source_field=rec.source_field,
                        source_value=rec.source_value,
                        source_unit=rec.source_unit,
                        normalized_value=rec.normalized_value,
                        normalized_unit=rec.normalized_unit,
                        derivation_type=rec.derivation_type,
                        calculation_method=rec.calculation_method,
                        calculation_version=rec.calculation_version,
                        calculation_crs=rec.calculation_crs,
                        parser_version=rec.parser_version,
                    )
                )

            session.add_all(
                FlightTrackPoint(
                    organization_id=organization_id,
                    flight_id=flight.id,
                    sequence_index=point.sequence_index,
                    recorded_at=point.recorded_at,
                    position=f"SRID=4326;POINT({point.longitude} {point.latitude})",
                    altitude_m=point.altitude_m,
                )
                for point in normalized.track_points
            )

            run = await processing_service.get_processing_run(session, run_id)
            run.result_dataset_version = next_version
            run.parser_version = parsed.parser_version
            run.calculation_version = coverage.algorithm_version
            run.stage = FlightProcessingStage.READY
            run.status = ProcessingRunStatus.SUCCEEDED
            run.finished_at = datetime.now(UTC)

            await record_audit_event(
                session,
                organization_id=organization_id,
                actor_user_id=None,
                event_type="flight.processed",
                entity_type="flight",
                entity_id=flight.id,
                detail={
                    "source_file_id": str(source_file_id),
                    "processing_run_id": str(run_id),
                    "result_dataset_version": next_version,
                },
            )
    except Exception as exc:
        await _maybe_retry_or_fail(
            organization_id, run_id, FlightProcessingStage.ANALYSIS_FAILED,
            f"persistence failed: {exc}", exc,
        )
        return

    logger.info("flight_parse_succeeded", run_id=str(run_id), flight_id=str(flight.id))


async def _maybe_retry_or_fail(
    organization_id: uuid.UUID,
    run_id: uuid.UUID,
    stage: FlightProcessingStage,
    message: str,
    cause: Exception,
) -> None:
    """Transient-failure path (ARCHITECTURE.md §17): retry while attempts
    remain, otherwise fail terminally. Never silently marks a failed run as
    completed.
    """
    async with tenant_session(organization_id) as session:
        run = await processing_service.get_processing_run(session, run_id)
        attempts_remaining = run is not None and run.attempt < run.max_attempts
        if attempts_remaining:
            run.attempt += 1
            run.status = ProcessingRunStatus.RETRYING
            run.error = {"message": message}
            await session.flush()

    if attempts_remaining:
        logger.warning("flight_parse_retrying", run_id=str(run_id), message=message)
        raise _RetryableError(message) from cause

    await _fail(organization_id, run_id, stage, message)
