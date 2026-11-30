"""The flight-parsing ProcessingRun task (FLIGHT_DATA_SPEC.md §4-§10;
ARCHITECTURE.md §17). Runs the full validate -> identify -> parse -> normalize
-> analyze -> persist pipeline, updating ProcessingRun.stage once per
transaction so status is observable mid-processing, never only at the end.

Branches on the uploaded file's role (ADR 0002): a PRIMARY file (DJI/XAG
KML/KMZ) defines a new Flight or reprocesses an existing one exactly as
before. An ENRICHMENT file (DJI Excel) instead matches each of its rows
against existing Flights in the same Job and merges matched rows' fields in -
see app.flights.normalization.matching and .service.merge_enrichment_row.
"""

import asyncio
import uuid
from datetime import UTC, datetime

import structlog
from sqlalchemy import select

from app.audit.service import record_audit_event
from app.flights.ingestion.models import FlightSourceFile, SourceFormat
from app.flights.normalization import linking
from app.flights.normalization.flight_type import operator_flight_type
from app.flights.normalization.matching import FlightTimeWindow, match_enrichment_row
from app.flights.normalization.models import (
    Flight,
    FlightSourceLink,
    FlightSourceMatchStatus,
    FlightSourceRole,
    FlightTrackPoint,
    FlightValueProvenance,
)
from app.flights.normalization.service import (
    CurrentFlightState,
    determine_flight_type,
    normalize_flight,
)
from app.flights.normalization.service import (
    merge_enrichment_row as build_enrichment_merge,
)
from app.flights.parsers.base import ParserError
from app.flights.parsers.registry import is_xlsx, parse_enrichment_source, parse_flight_source
from app.geospatial.coverage import analyze_coverage
from app.processing import service as processing_service
from app.processing.models import FlightProcessingStage, ProcessingRunStatus
from app.shared.db import engine as shared_engine
from app.shared.db import tenant_session
from app.shared.storage import StorageService
from app.worker import celery_app

logger = structlog.get_logger(__name__)

_ENRICHMENT_MANUFACTURER_KEY = {SourceFormat.DJI_XLSX: "dji_xlsx"}


async def _run_flight_parse_and_release_pool(run_id: uuid.UUID, organization_id: uuid.UUID) -> None:
    """Wraps _run_flight_parse with engine disposal in the same event loop.

    app.shared.db.engine is a module-level singleton that outlives any single
    task. Each Celery task invocation gets its own asyncio.run() (below) - a
    fresh event loop, run to completion, then closed - but the engine's
    connection pool is shared across every task the worker process ever
    handles. A connection opened under one task's loop is unusable once that
    loop closes: the pool has no way to know this and will try to reuse or
    gracefully close it on the very next task, which fails with a confusing
    "Event loop is closed" / "'NoneType' object has no attribute 'send'"
    error - not a transient fluke, but a guaranteed failure on every task
    after the first for the life of the worker process. This is exactly the
    problem tests/conftest.py's _dispose_shared_db_engine_after_test fixture
    already documents and works around for pytest's per-test event loops;
    disposing here applies the identical fix to the real worker, which has
    no equivalent per-task teardown hook of its own.
    """
    try:
        await _run_flight_parse(run_id, organization_id)
    finally:
        await shared_engine.dispose()


@celery_app.task(name="flights.parse", bind=True, max_retries=2, default_retry_delay=30)
def flight_parse_task(self, processing_run_id: str, organization_id: str) -> None:
    try:
        asyncio.run(
            _run_flight_parse_and_release_pool(uuid.UUID(processing_run_id), uuid.UUID(organization_id))
        )
    except _RetryableError as exc:
        raise self.retry(exc=exc.__cause__ or exc) from exc


class _RetryableError(Exception):
    pass


async def _fail(
    organization_id: uuid.UUID, run_id: uuid.UUID, stage: FlightProcessingStage, message: str,
    detail: dict | None = None,
) -> None:
    async with tenant_session(organization_id) as session:
        await processing_service.mark_stage(
            session, run_id, stage, error={"message": message, **(detail or {})}
        )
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

    if is_xlsx(filename, raw_content):
        await _run_enrichment_parse(
            organization_id, run_id, job_id=job_id, source_file_id=source_file_id,
            filename=filename, raw_content=raw_content,
        )
    else:
        await _run_primary_parse(
            organization_id, run_id, job_id=job_id, source_file_id=source_file_id,
            filename=filename, raw_content=raw_content,
        )


async def _run_primary_parse(
    organization_id: uuid.UUID, run_id: uuid.UUID, *,
    job_id: uuid.UUID, source_file_id: uuid.UUID, filename: str, raw_content: bytes,
) -> None:
    try:
        detected_source_format, parsed = parse_flight_source(filename, raw_content)
    except ParserError as exc:
        # Malformed/unsupported input is not transient - retrying will not help.
        await _fail(organization_id, run_id, FlightProcessingStage.PARSE_FAILED, str(exc))
        return

    async with tenant_session(organization_id) as session:
        # FlightSourceFile.source_format starts as UNKNOWN at upload time
        # (the real format is only known once detection/parsing succeeds) -
        # update it now so it reflects the actually-detected format
        # (e.g. dji_kml, dji_kmz, xag_kml, xag_kmz) rather than staying
        # UNKNOWN forever.
        source_file = await session.get(FlightSourceFile, source_file_id)
        source_file.source_format = detected_source_format
        await processing_service.mark_stage(session, run_id, FlightProcessingStage.NORMALIZING)
        await processing_service.mark_stage(session, run_id, FlightProcessingStage.ANALYZING)
        # On reprocess, the operator's flight type choice (if any) wins over
        # the parser default (app.flights.normalization.flight_type).
        known_flight_id = await linking.get_flight_id_for_primary_source_file(
            session, source_file_id=source_file_id
        )
        operator_type = (
            await operator_flight_type(session, known_flight_id) if known_flight_id else None
        )

    coverage = analyze_coverage(
        route_geometry_wgs84=parsed.route_geometry,
        field_boundary_geometry_wgs84=parsed.field_boundary_geometry,
        swath_width_m=parsed.swath_width_m,
    )
    flight_type = operator_type or determine_flight_type(parsed)
    normalized = normalize_flight(
        parsed, coverage, source_file_id=source_file_id, flight_type=flight_type
    )

    try:
        async with tenant_session(organization_id) as session:
            existing_flight_id = await linking.get_flight_id_for_primary_source_file(
                session, source_file_id=source_file_id
            )
            existing_flight = (
                await session.get(Flight, existing_flight_id) if existing_flight_id else None
            )
            next_version = (existing_flight.result_dataset_version + 1) if existing_flight else 1

            if existing_flight:
                # A previous enrichment merge (ADR 0002) may already have
                # filled pilot_name/task_type from an Excel file. A KML
                # reprocess must not clobber that with None just because this
                # source never had it - only a genuine new primary-source
                # value takes precedence (fill-gap logic runs the other
                # direction in merge_enrichment_row, but a *primary* re-parse
                # is the authoritative source when it does have a value).
                preserved_pilot_name = existing_flight.pilot_name
                preserved_task_type = existing_flight.task_type
                # Same reasoning for source_specific_data: an enrichment
                # merge writes its own namespace key (e.g. "dji_xlsx") into
                # this JSONB dict. A primary reparse only knows how to
                # produce its own namespace (e.g. "dji") - a plain replace
                # would silently drop the enrichment namespace.
                preserved_specific = dict(existing_flight.source_specific_data or {})
                for key, value in normalized.flight_fields.items():
                    setattr(existing_flight, key, value)
                if existing_flight.pilot_name is None and preserved_pilot_name is not None:
                    existing_flight.pilot_name = preserved_pilot_name
                if existing_flight.task_type is None and preserved_task_type is not None:
                    existing_flight.task_type = preserved_task_type
                merged_specific = {**preserved_specific, **(existing_flight.source_specific_data or {})}
                existing_flight.source_specific_data = merged_specific or None
                existing_flight.processing_run_id = run_id
                existing_flight.result_dataset_version = next_version
                flight = existing_flight
                # Scoped to this source file only (not the whole flight) - an
                # enrichment file's provenance/merge must survive a primary
                # (KML) reprocess untouched (ADR 0002 decision 1).
                await session.execute(
                    FlightValueProvenance.__table__.delete().where(
                        FlightValueProvenance.flight_id == existing_flight.id,
                        FlightValueProvenance.source_file_id == source_file_id,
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
                    processing_run_id=run_id,
                    result_dataset_version=next_version,
                    **normalized.flight_fields,
                )
                session.add(flight)
                await session.flush()
                session.add(
                    FlightSourceLink(
                        organization_id=organization_id,
                        source_file_id=source_file_id,
                        flight_id=flight.id,
                        role=FlightSourceRole.PRIMARY,
                        source_row_index=-1,
                        match_status=FlightSourceMatchStatus.MATCHED,
                        match_method="primary_upload",
                        processing_run_id=run_id,
                    )
                )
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


async def _run_enrichment_parse(
    organization_id: uuid.UUID, run_id: uuid.UUID, *,
    job_id: uuid.UUID, source_file_id: uuid.UUID, filename: str, raw_content: bytes,
) -> None:
    try:
        source_format, parsed = parse_enrichment_source(filename, raw_content)
    except ParserError as exc:
        await _fail(organization_id, run_id, FlightProcessingStage.PARSE_FAILED, str(exc))
        return

    async with tenant_session(organization_id) as session:
        # See the identical comment in _run_primary_parse - same rationale
        # applies to enrichment files (e.g. dji_xlsx).
        source_file = await session.get(FlightSourceFile, source_file_id)
        source_file.source_format = source_format
        await processing_service.mark_stage(session, run_id, FlightProcessingStage.MATCHING)

    manufacturer_key = _ENRICHMENT_MANUFACTURER_KEY.get(source_format, source_format.value)
    row_reports: list[dict] = []

    try:
        async with tenant_session(organization_id) as session:
            existing_links = {
                link.source_row_index: link
                for link in await linking.list_links_for_source_file(session, source_file_id=source_file_id)
                if link.role == FlightSourceRole.ENRICHMENT
            }

            candidate_rows = (
                await session.execute(
                    select(Flight.id, Flight.started_at, Flight.ended_at)
                    .join(FlightSourceLink, FlightSourceLink.flight_id == Flight.id)
                    .where(Flight.job_id == job_id, FlightSourceLink.role == FlightSourceRole.PRIMARY)
                )
            ).all()
            candidates = [
                FlightTimeWindow(flight_id=r.id, started_at=r.started_at, ended_at=r.ended_at)
                for r in candidate_rows
            ]

            claimed: set[uuid.UUID] = {
                link.flight_id
                for link in existing_links.values()
                if link.match_method == "manual" and link.flight_id is not None
            }
            any_unresolved = False

            for row in parsed.rows:
                existing_link = existing_links.get(row.row_index)
                if existing_link is not None and existing_link.match_method == "manual":
                    # A manual decision must never be silently overridden by
                    # an automatic reprocess (ADR 0002 decision 2).
                    row_reports.append(
                        {
                            "row_index": row.row_index,
                            "status": existing_link.match_status.value,
                            "manual": True,
                            "warnings": row.warnings,
                        }
                    )
                    continue

                outcome = match_enrichment_row(row, candidates, already_claimed=claimed)

                if outcome.status == "matched":
                    claimed.add(outcome.flight_id)
                    flight = await session.get(Flight, outcome.flight_id)
                    current = CurrentFlightState(
                        pilot_name=flight.pilot_name,
                        task_type=flight.task_type,
                        started_at=flight.started_at,
                        ended_at=flight.ended_at,
                        duration_seconds=(
                            float(flight.duration_seconds) if flight.duration_seconds is not None else None
                        ),
                        source_specific_data=flight.source_specific_data,
                    )
                    merge = build_enrichment_merge(
                        row, current,
                        source_file_id=source_file_id, source_format=source_format.value,
                        manufacturer_key=manufacturer_key,
                    )
                    for key, value in merge.field_updates.items():
                        setattr(flight, key, value)
                    # Compare before/after, not just "did this row have any
                    # candidate warnings" - reprocessing identical content
                    # regenerates the same warnings every time, which must not
                    # look like a change (idempotency, same reasoning as the
                    # source_specific_data fix in merge_enrichment_row).
                    warnings_before = set(flight.quality_warnings or [])
                    warnings_after = warnings_before | set(merge.quality_warnings)
                    if warnings_after != warnings_before:
                        flight.quality_warnings = sorted(warnings_after)
                    if merge.field_updates or warnings_after != warnings_before:
                        flight.result_dataset_version += 1
                        flight.processing_run_id = run_id
                    for rec in merge.provenance_records:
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
                                parser_version=parsed.parser_version,
                            )
                        )

                if outcome.status != "matched":
                    any_unresolved = True

                link_kwargs = dict(
                    organization_id=organization_id,
                    source_file_id=source_file_id,
                    flight_id=outcome.flight_id,
                    role=FlightSourceRole.ENRICHMENT,
                    source_row_index=row.row_index,
                    match_status=FlightSourceMatchStatus(outcome.status),
                    match_method=outcome.method,
                    match_candidate_flight_ids=(
                        [str(fid) for fid in outcome.candidate_flight_ids]
                        if outcome.status == "ambiguous"
                        else None
                    ),
                    raw_row_data=row.raw_row_data,
                    processing_run_id=run_id,
                )
                if existing_link is not None:
                    for key, value in link_kwargs.items():
                        setattr(existing_link, key, value)
                else:
                    session.add(FlightSourceLink(**link_kwargs))

                row_reports.append(
                    {
                        "row_index": row.row_index,
                        "status": outcome.status,
                        "flight_id": str(outcome.flight_id) if outcome.flight_id else None,
                        "candidate_flight_ids": [str(fid) for fid in outcome.candidate_flight_ids],
                        # Why this row is ambiguous/unmatched (e.g. an
                        # unparseable Flight time) - not just that it is.
                        "warnings": row.warnings,
                    }
                )

            await session.flush()

            run = await processing_service.get_processing_run(session, run_id)
            run.parser_version = parsed.parser_version

            await record_audit_event(
                session,
                organization_id=organization_id,
                actor_user_id=None,
                event_type="flight.enrichment_processed",
                entity_type="flight_source_file",
                entity_id=source_file_id,
                detail={"processing_run_id": str(run_id), "rows": row_reports},
            )
    except Exception as exc:
        await _maybe_retry_or_fail(
            organization_id, run_id, FlightProcessingStage.NORMALIZATION_FAILED,
            f"enrichment merge failed: {exc}", exc,
        )
        return

    if any_unresolved:
        await _fail(
            organization_id, run_id, FlightProcessingStage.MATCHING_FAILED,
            "One or more enrichment rows could not be automatically matched to a flight",
            detail={"rows": row_reports},
        )
        return

    async with tenant_session(organization_id) as session:
        run = await processing_service.get_processing_run(session, run_id)
        run.stage = FlightProcessingStage.READY
        run.status = ProcessingRunStatus.SUCCEEDED
        run.finished_at = datetime.now(UTC)
        await session.flush()

    logger.info("enrichment_parse_succeeded", run_id=str(run_id), rows=len(row_reports))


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
