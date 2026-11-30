import io
import uuid

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    status,
)
from geoalchemy2.shape import to_shape
from shapely.geometry import mapping
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.flights.ingestion import service as ingestion_service
from app.flights.ingestion.models import FlightSourceFile
from app.flights.normalization import linking
from app.flights.normalization.flight_type import operator_choice_row
from app.flights.normalization.models import (
    Flight,
    FlightSourceLink,
    FlightSourceMatchStatus,
    FlightSourceRole,
    FlightValueProvenance,
)
from app.flights.normalization.service import CurrentFlightState, merge_enrichment_row
from app.flights.parsers.base import EnrichmentRow
from app.flights.schemas import (
    AttachEnrichmentRowRequest,
    FlightDetailResponse,
    FlightReprocessResponse,
    FlightSourceLinkResponse,
    FlightSourceSummary,
    FlightTypeUpdateRequest,
    FlightUploadResponse,
    ProcessingRunResponse,
    ProvenanceEntryResponse,
    UploadWarning,
)
from app.jobs.models import Job
from app.processing import service as processing_service
from app.processing.models import ProcessingRunStatus
from app.processing.tasks import flight_parse_task
from app.shared.db import get_db_session
from app.shared.storage import StorageService

router = APIRouter(tags=["flights"])


def _enqueue_flight_parse(processing_run_id: uuid.UUID, organization_id: uuid.UUID) -> None:
    # Runs as a Starlette BackgroundTask, i.e. after the request's DB
    # transaction has already committed (ARCHITECTURE.md §17) - the worker is
    # guaranteed to find the ProcessingRun/FlightSourceFile rows it needs.
    flight_parse_task.delay(str(processing_run_id), str(organization_id))


@router.post("/flights/upload", response_model=FlightUploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_flight(
    background_tasks: BackgroundTasks,
    job_id: uuid.UUID = Form(...),
    file: UploadFile = File(...),
    force: bool = Form(default=False),
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> FlightUploadResponse:
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    content = await file.read()
    filename = file.filename or "upload"

    try:
        ingestion_service.validate_upload(
            filename=filename, size_bytes=len(content), content_head=content[:64]
        )
    except ingestion_service.UploadValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    checksum = ingestion_service.compute_sha256(content)
    warnings: list[UploadWarning] = []

    existing = await ingestion_service.find_same_job_duplicate(session, job_id=job_id, checksum=checksum)
    if existing is not None and not force:
        existing_runs = await processing_service.list_processing_runs_for_source_file(session, existing.id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "An identical file was already uploaded to this job.",
                "existing_source_file_id": str(existing.id),
                "latest_processing_run_id": str(existing_runs[0].id) if existing_runs else None,
                "resolution": "Retry with force=true to upload anyway, or reprocess the existing file.",
            },
        )

    cross_job_duplicates = await ingestion_service.find_cross_job_duplicates(
        session, job_id=job_id, checksum=checksum
    )
    if cross_job_duplicates:
        warnings.append(
            UploadWarning(
                code="duplicate_in_other_job",
                message="An identical file already exists in another job in this organization.",
                other_job_ids=[f.job_id for f in cross_job_duplicates],
            )
        )

    storage = StorageService()
    storage_key = storage.generate_storage_key(
        organization_id=context.organization_id, category="flight-sources", filename=filename
    )
    storage.upload(
        key=storage_key,
        fileobj=io.BytesIO(content),
        content_type=ingestion_service.guess_content_type(filename),
    )

    source_file = FlightSourceFile(
        organization_id=context.organization_id,
        job_id=job_id,
        uploader_id=context.user_id,
        original_filename=filename,
        mime_type=file.content_type or ingestion_service.guess_content_type(filename),
        size_bytes=len(content),
        sha256_checksum=checksum,
        storage_key=storage_key,
        duplicate_of_file_id=existing.id if (existing is not None and force) else None,
    )
    session.add(source_file)
    await session.flush()

    run = await processing_service.create_processing_run(
        session,
        organization_id=context.organization_id,
        task_type="flight_parse",
        source_file_id=source_file.id,
        job_id=job_id,
    )

    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="flight_source_file.uploaded",
        entity_type="flight_source_file",
        entity_id=source_file.id,
        detail={"job_id": str(job_id), "filename": filename, "sha256": checksum},
    )

    background_tasks.add_task(_enqueue_flight_parse, run.id, context.organization_id)

    return FlightUploadResponse(
        source_file_id=source_file.id,
        processing_run=ProcessingRunResponse.model_validate(run),
        warnings=warnings,
    )


@router.get("/processing-runs/{run_id}", response_model=ProcessingRunResponse)
async def get_processing_run(
    run_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> ProcessingRunResponse:
    run = await processing_service.get_processing_run(session, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Processing run not found")
    return ProcessingRunResponse.model_validate(run)


async def _get_flight_or_404(session: AsyncSession, flight_id: uuid.UUID) -> Flight:
    flight = await session.get(Flight, flight_id)
    if flight is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Flight not found")
    return flight


@router.get("/flights/{flight_id}", response_model=FlightDetailResponse)
async def get_flight_detail(
    flight_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> FlightDetailResponse:
    flight = await _get_flight_or_404(session, flight_id)
    links = await linking.list_links_for_flight(session, flight_id=flight_id)
    source_files: list[FlightSourceSummary] = []
    for link in links:
        source_file = await session.get(FlightSourceFile, link.source_file_id)
        source_files.append(
            FlightSourceSummary(
                source_file_id=link.source_file_id,
                original_filename=source_file.original_filename if source_file else "",
                role=link.role,
                source_row_index=link.source_row_index,
                match_status=link.match_status,
                match_method=link.match_method,
            )
        )

    return FlightDetailResponse(
        id=flight.id,
        job_id=flight.job_id,
        flight_type=flight.flight_type,
        source_format=flight.source_format,
        parser_version=flight.parser_version,
        result_dataset_version=flight.result_dataset_version,
        source_files=source_files,
        aircraft_manufacturer=flight.aircraft_manufacturer,
        aircraft_model=flight.aircraft_model,
        aircraft_identifier=flight.aircraft_identifier,
        pilot_name=flight.pilot_name,
        started_at=flight.started_at,
        ended_at=flight.ended_at,
        duration_seconds=float(flight.duration_seconds) if flight.duration_seconds is not None else None,
        task_type=flight.task_type,
        application_product=flight.application_product,
        application_dosage_value=(
            float(flight.application_dosage_value) if flight.application_dosage_value is not None else None
        ),
        application_dosage_unit=flight.application_dosage_unit,
        application_volume_liters=(
            float(flight.application_volume_liters) if flight.application_volume_liters is not None else None
        ),
        field_area_m2=float(flight.field_area_m2) if flight.field_area_m2 is not None else None,
        covered_area_m2=float(flight.covered_area_m2) if flight.covered_area_m2 is not None else None,
        coverage_percentage=(
            float(flight.coverage_percentage) if flight.coverage_percentage is not None else None
        ),
        uncovered_area_m2=float(flight.uncovered_area_m2) if flight.uncovered_area_m2 is not None else None,
        calculation_crs=flight.calculation_crs,
        has_route=flight.route_geometry is not None,
        has_field_boundary=flight.field_boundary_geometry is not None,
        has_coverage=flight.coverage_geometry is not None,
        quality_warnings=flight.quality_warnings or [],
        filename_timestamp=(flight.task_metadata or {}).get("filename_timestamp"),
    )


_IN_FLIGHT_STATUSES = (
    ProcessingRunStatus.PENDING,
    ProcessingRunStatus.RUNNING,
    ProcessingRunStatus.RETRYING,
)


async def _start_reprocess(
    session: AsyncSession,
    context: RequestContext,
    flight: Flight,
    background_tasks: BackgroundTasks,
    *,
    event_type: str,
    detail: dict | None = None,
) -> FlightReprocessResponse:
    """A new ProcessingRun for the flight's primary source file, enqueued
    (see reprocess_flight for the guarantees). Shared by reprocess and the
    flight type change, which needs a re-normalization to apply."""
    primary_link = await linking.get_primary_link(session, flight_id=flight.id)
    if primary_link is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Flight has no primary source file to reprocess",
        )
    source_file_id = primary_link.source_file_id

    # Row-level lock on the source file for the rest of this transaction: two
    # concurrent reprocess requests for the same file must not both pass the
    # in-flight check below before either commits its new ProcessingRun. The
    # second request blocks here until the first's transaction ends, then
    # re-reads and correctly sees the run the first one just created.
    await session.execute(
        select(FlightSourceFile.id).where(FlightSourceFile.id == source_file_id).with_for_update()
    )

    # Idempotency/concurrency guard: refuse to start a second run while one
    # is already in flight for this source file, mirroring the existing
    # duplicate-upload 409 pattern in upload_flight() above.
    existing_runs = await processing_service.list_processing_runs_for_source_file(session, source_file_id)
    in_flight_run = next((r for r in existing_runs if r.status in _IN_FLIGHT_STATUSES), None)
    if in_flight_run is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "A processing run is already in progress for this flight's source file.",
                "processing_run_id": str(in_flight_run.id),
                "status": in_flight_run.status.value,
            },
        )

    run = await processing_service.create_processing_run(
        session,
        organization_id=context.organization_id,
        task_type="flight_parse",
        source_file_id=source_file_id,
        job_id=flight.job_id,
    )

    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type=event_type,
        entity_type="flight",
        entity_id=flight.id,
        detail={
            "source_file_id": str(source_file_id),
            "processing_run_id": str(run.id),
            **(detail or {}),
        },
    )

    background_tasks.add_task(_enqueue_flight_parse, run.id, context.organization_id)

    return FlightReprocessResponse(
        flight_id=flight.id,
        source_file_id=source_file_id,
        processing_run=ProcessingRunResponse.model_validate(run),
    )


@router.put(
    "/flights/{flight_id}/flight-type",
    response_model=FlightReprocessResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def set_flight_type(
    flight_id: uuid.UUID,
    payload: FlightTypeUpdateRequest,
    background_tasks: BackgroundTasks,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> FlightReprocessResponse:
    """The operator says whether a flight sprayed (application) or only
    looked (reconnaissance) - FLIGHT_DATA_SPEC.md §7's "otherwise from
    operator input", since no export seen so far says so itself.

    Stored as a USER_ENTERED provenance row that survives reprocessing
    (app.flights.normalization.flight_type), set on the flight at once, and
    followed by a reprocess of the primary source so the flight's
    application and coverage fields and warnings match the new type
    (normalize_flight drops them for reconnaissance). Same 409 as
    reprocess when a run is already in progress - nothing is changed then.
    """
    flight = await _get_flight_or_404(session, flight_id)
    previous = flight.flight_type
    response = await _start_reprocess(
        session,
        context,
        flight,
        background_tasks,
        event_type="flight.flight_type_set",
        detail={"from": previous.value, "to": payload.flight_type.value},
    )
    flight.flight_type = payload.flight_type
    session.add(
        operator_choice_row(
            organization_id=context.organization_id,
            flight_id=flight.id,
            flight_type=payload.flight_type,
            previous=previous,
        )
    )
    await session.flush()
    return response


@router.post(
    "/flights/{flight_id}/reprocess",
    response_model=FlightReprocessResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def reprocess_flight(
    flight_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> FlightReprocessResponse:
    """Reprocess a Flight's primary (geometry-defining) source file with the
    current parser (FLIGHT_DATA_SPEC.md §17): creates a new ProcessingRun
    against the same, unchanged FlightSourceFile - the same mechanism the
    upload endpoint uses, never a second processing pathway. The source file
    itself is never re-uploaded or mutated; only a new ProcessingRun row is
    created (history of prior attempts is preserved, never overwritten).

    RLS/organization scoping is identical to every other flight-scoped
    endpoint (_get_flight_or_404): a Flight belonging to another organization
    is indistinguishable from a nonexistent one and returns 404. Since a
    Flight belongs to exactly one Job, and its primary source file always
    belongs to that same Job, there is no separate cross-Job check to make
    here (unlike the enrichment-row manual attach endpoint, which links two
    independently-chosen resources).
    """
    flight = await _get_flight_or_404(session, flight_id)
    return await _start_reprocess(
        session, context, flight, background_tasks, event_type="flight.reprocess_requested"
    )


@router.get("/flights/{flight_id}/map")
async def get_flight_map(
    flight_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    """GeoJSON FeatureCollection for MapLibre (ARCHITECTURE.md §16). Only
    layers backed by actual data are included - nothing is shown as
    authoritative if unavailable.
    """
    flight = await _get_flight_or_404(session, flight_id)
    features = []

    if flight.field_boundary_geometry is not None:
        features.append(
            {
                "type": "Feature",
                "properties": {"layer": "field_boundary", "source": "flight_source"},
                "geometry": mapping(to_shape(flight.field_boundary_geometry)),
            }
        )
    if flight.route_geometry is not None:
        features.append(
            {
                "type": "Feature",
                "properties": {"layer": "flight_route", "source": "flight_source"},
                "geometry": mapping(to_shape(flight.route_geometry)),
            }
        )
    if flight.coverage_geometry is not None:
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "layer": "calculated_coverage",
                    "source": "calculated",
                    "calculation_crs": flight.calculation_crs,
                    "algorithm_version": flight.analysis_algorithm_version,
                },
                "geometry": mapping(to_shape(flight.coverage_geometry)),
            }
        )

    return {"type": "FeatureCollection", "features": features}


@router.get("/flights/{flight_id}/provenance", response_model=list[ProvenanceEntryResponse])
async def get_flight_provenance(
    flight_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[FlightValueProvenance]:
    await _get_flight_or_404(session, flight_id)
    result = await session.execute(
        select(FlightValueProvenance).where(FlightValueProvenance.flight_id == flight_id)
    )
    return list(result.scalars().all())


@router.get(
    "/flights/source-files/{source_file_id}/rows", response_model=list[FlightSourceLinkResponse]
)
async def list_enrichment_rows(
    source_file_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[FlightSourceLink]:
    """Every row-resolution outcome for an enrichment source file (ADR 0002) -
    including AMBIGUOUS/UNMATCHED rows an operator needs to resolve manually.
    """
    source_file = await session.get(FlightSourceFile, source_file_id)
    if source_file is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source file not found")
    return await linking.list_links_for_source_file(session, source_file_id=source_file_id)


@router.post(
    "/flights/source-files/{source_file_id}/rows/{row_index}/attach",
    response_model=FlightSourceLinkResponse,
)
async def attach_enrichment_row(
    source_file_id: uuid.UUID,
    row_index: int,
    payload: AttachEnrichmentRowRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> FlightSourceLink:
    """Manually resolve an AMBIGUOUS/UNMATCHED enrichment row to a specific
    Flight (ADR 0002 decision 2). Merges the row's already-stored
    raw_row_data synchronously - no source-file re-download/re-parse needed.
    A later automatic reprocess of this file skips rows resolved this way.
    """
    source_file = await session.get(FlightSourceFile, source_file_id)
    if source_file is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source file not found")

    links = await linking.list_links_for_source_file(session, source_file_id=source_file_id)
    link = next((link for link in links if link.source_row_index == row_index), None)
    if link is None or link.role != FlightSourceRole.ENRICHMENT:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Enrichment row not found")

    flight = await session.get(Flight, payload.flight_id)
    if flight is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target flight not found")
    if flight.job_id != source_file.job_id:
        # Automatic matching only ever considers candidates in the same Job
        # (app.processing.tasks._run_enrichment_parse) - a manual override
        # must not be able to bypass that boundary (FLIGHT_DATA_SPEC.md §18
        # scopes source-file relationships per Job, not per organization).
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Target flight does not belong to the same job as this source file",
        )

    row = EnrichmentRow(
        row_index=link.source_row_index,
        started_at=None,
        ended_at=None,
        duration_seconds=None,
        task_type=(link.raw_row_data or {}).get("Task Type"),
        pilot_name=(link.raw_row_data or {}).get("Pliot Name") or (link.raw_row_data or {}).get("Pilot Name"),
        aircraft_nickname=(link.raw_row_data or {}).get("Aircraft name"),
        battery_serial_number=(link.raw_row_data or {}).get("Battery SN"),
        raw_row_data=link.raw_row_data or {},
        warnings=[],
    )
    current = CurrentFlightState(
        pilot_name=flight.pilot_name,
        task_type=flight.task_type,
        started_at=flight.started_at,
        ended_at=flight.ended_at,
        duration_seconds=float(flight.duration_seconds) if flight.duration_seconds is not None else None,
        source_specific_data=flight.source_specific_data,
    )
    merge = merge_enrichment_row(
        row, current,
        source_file_id=source_file_id, source_format="dji_xlsx", manufacturer_key="dji_xlsx",
    )
    for key, value in merge.field_updates.items():
        setattr(flight, key, value)
    warnings_before = set(flight.quality_warnings or [])
    warnings_after = warnings_before | set(merge.quality_warnings)
    if warnings_after != warnings_before:
        flight.quality_warnings = sorted(warnings_after)
    if merge.field_updates or warnings_after != warnings_before:
        flight.result_dataset_version += 1

    for rec in merge.provenance_records:
        session.add(
            FlightValueProvenance(
                organization_id=context.organization_id,
                flight_id=flight.id,
                field_name=rec.field_name,
                source_file_id=rec.source_file_id,
                source_format=rec.source_format,
                source_field=rec.source_field,
                source_value=rec.source_value,
                normalized_value=rec.normalized_value,
                derivation_type=rec.derivation_type,
            )
        )

    link.flight_id = flight.id
    link.match_status = FlightSourceMatchStatus.MATCHED
    link.match_method = "manual"
    link.matched_by_user_id = context.user_id
    link.match_candidate_flight_ids = None
    await session.flush()

    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="flight_source_link.manually_matched",
        entity_type="flight_source_link",
        entity_id=link.id,
        detail={"source_file_id": str(source_file_id), "row_index": row_index, "flight_id": str(flight.id)},
    )

    return link


@router.get("/flights/{flight_id}/export")
async def export_flight(
    flight_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> dict:
    """First structured customer export (PROJECT_SPEC.md §14, §24). Reads only
    normalized/validated data, never raw source XML directly (FLIGHT_DATA_SPEC.md §20).
    """
    flight = await _get_flight_or_404(session, flight_id)

    def value_or_unavailable(value, unit: str | None = None) -> dict:
        if value is None:
            return {"available": False, "value": None, "unit": None}
        return {"available": True, "value": value, "unit": unit}

    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="flight.exported",
        entity_type="flight",
        entity_id=flight.id,
    )

    return {
        "flight_id": str(flight.id),
        "job_id": str(flight.job_id),
        "source": {
            "format": flight.source_format.value,
            "parser_version": flight.parser_version,
        },
        "aircraft": {
            "manufacturer": flight.aircraft_manufacturer,
            "model": flight.aircraft_model,
        },
        "timing": {
            "started_at": flight.started_at.isoformat() if flight.started_at else None,
            "ended_at": flight.ended_at.isoformat() if flight.ended_at else None,
            "duration": value_or_unavailable(
                float(flight.duration_seconds) if flight.duration_seconds is not None else None, "s"
            ),
        },
        "coverage": {
            "field_area": value_or_unavailable(
                float(flight.field_area_m2) if flight.field_area_m2 is not None else None, "m2"
            ),
            "covered_area": value_or_unavailable(
                float(flight.covered_area_m2) if flight.covered_area_m2 is not None else None, "m2"
            ),
            "coverage_percentage": value_or_unavailable(
                float(flight.coverage_percentage) if flight.coverage_percentage is not None else None,
                "percent",
            ),
        },
        "application": {
            "product": value_or_unavailable(flight.application_product),
            "volume": value_or_unavailable(
                float(flight.application_volume_liters)
                if flight.application_volume_liters is not None
                else None,
                "L",
            ),
        },
        "data_quality": {"warnings": flight.quality_warnings or []},
    }
