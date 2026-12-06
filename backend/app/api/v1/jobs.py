import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from geoalchemy2.shape import to_shape
from shapely.geometry import mapping
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.customers.models import Customer
from app.flights.ingestion.models import FlightSourceFile
from app.flights.normalization.models import Flight, FlightSourceLink
from app.flights.schemas import FlightSourceSummary
from app.jobs.aircraft import AircraftFlightInput, aircraft_nickname, summarize_job_aircraft
from app.jobs.models import Job
from app.jobs.parcel_coverage import compute_job_parcel_coverage
from app.jobs.schemas import (
    JobAircraft,
    JobAircraftResponse,
    JobConcurrentFlights,
    JobCreateRequest,
    JobFlightSourceSummary,
    JobFlightSummary,
    JobResponse,
    JobUpdateRequest,
    ParcelCoverageFlight,
    ParcelCoverageResponse,
    ParcelCoverageStatus,
)
from app.processing.models import ProcessingRun
from app.properties.models import Property
from app.shared.db import get_db_session

router = APIRouter(prefix="/jobs", tags=["jobs"])


async def _to_responses(session: AsyncSession, jobs: list[Job]) -> list[JobResponse]:
    """Attach customer/property display names in two batched queries,
    regardless of how many jobs are being rendered - the same N+1-avoidance
    pattern as GET /jobs/{id}/flights above.
    """
    customer_ids = {j.customer_id for j in jobs if j.customer_id is not None}
    property_ids = {j.property_id for j in jobs if j.property_id is not None}

    customer_names: dict[uuid.UUID, str] = {}
    if customer_ids:
        rows = await session.execute(
            select(Customer.id, Customer.name).where(Customer.id.in_(customer_ids))
        )
        customer_names = dict(rows.all())

    property_names: dict[uuid.UUID, str] = {}
    if property_ids:
        rows = await session.execute(
            select(Property.id, Property.name).where(Property.id.in_(property_ids))
        )
        property_names = dict(rows.all())

    return [
        JobResponse(
            id=job.id,
            reference=job.reference,
            customer_id=job.customer_id,
            property_id=job.property_id,
            customer_name=customer_names.get(job.customer_id) if job.customer_id else None,
            property_name=property_names.get(job.property_id) if job.property_id else None,
            status=job.status,
            planned_date=job.planned_date,
            notes=job.notes,
            service_requested=job.service_requested,
            work_type=job.work_type,
            created_at=job.created_at,
        )
        for job in jobs
    ]


async def _validate_references(
    session: AsyncSession, *, customer_id: uuid.UUID | None, property_id: uuid.UUID | None
) -> None:
    """RLS scopes these lookups to the caller's organization already - a
    cross-organization or nonexistent id is indistinguishable here, and both
    are correctly rejected as "not found" (SECURITY.md §16).
    """
    if customer_id is not None and await session.get(Customer, customer_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
    if property_id is not None and await session.get(Property, property_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Property not found")


@router.get("", response_model=list[JobResponse])
async def list_jobs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[JobResponse]:
    jobs = (
        (
            await session.execute(
                select(Job).order_by(Job.created_at.desc()).limit(limit).offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return await _to_responses(session, list(jobs))


@router.post("", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
async def create_job(
    payload: JobCreateRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> JobResponse:
    await _validate_references(session, customer_id=payload.customer_id, property_id=payload.property_id)

    job = Job(
        organization_id=context.organization_id,
        reference=payload.reference,
        customer_id=payload.customer_id,
        property_id=payload.property_id,
        planned_date=payload.planned_date,
        notes=payload.notes,
        service_requested=payload.service_requested,
    )
    session.add(job)
    await session.flush()
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="job.created",
        entity_type="job",
        entity_id=job.id,
        detail={"reference": job.reference},
    )
    responses = await _to_responses(session, [job])
    return responses[0]


async def _get_job_or_404(session: AsyncSession, job_id: uuid.UUID) -> Job:
    job = await session.get(Job, job_id)
    if job is None:
        # RLS already guarantees this can never return another organization's
        # job (ARCHITECTURE.md §13) - a missing row and a cross-tenant row look
        # identical here on purpose (SECURITY.md §16: safe error messages).
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return job


@router.get("/{job_id}", response_model=JobResponse)
async def get_job(
    job_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> JobResponse:
    job = await _get_job_or_404(session, job_id)
    responses = await _to_responses(session, [job])
    return responses[0]


@router.patch("/{job_id}", response_model=JobResponse)
async def update_job(
    job_id: uuid.UUID,
    payload: JobUpdateRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> JobResponse:
    job = await _get_job_or_404(session, job_id)
    changes = payload.model_dump(exclude_unset=True)

    if "customer_id" in changes or "property_id" in changes:
        await _validate_references(
            session,
            customer_id=changes.get("customer_id", job.customer_id),
            property_id=changes.get("property_id", job.property_id),
        )

    for field, value in changes.items():
        setattr(job, field, value)

    if changes:
        await record_audit_event(
            session,
            organization_id=context.organization_id,
            actor_user_id=context.user_id,
            event_type="job.updated",
            entity_type="job",
            entity_id=job.id,
            detail={"fields": sorted(changes)},
        )
    responses = await _to_responses(session, [job])
    return responses[0]


def _float_or_none(value: object) -> float | None:
    return None if value is None else float(value)  # Numeric columns come back as Decimal


@router.get("/{job_id}/flights", response_model=list[JobFlightSummary])
async def list_job_flights(
    job_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[JobFlightSummary]:
    """Aggregate view of a Job's Flights, each with its own source files.

    Exists because a Job's flight list is the frontend's primary Job-page
    view (UX principle: "Job -> Flights -> Flight -> Source files", not
    "Job -> files"), and there is no way to get "N flights with their
    linked source files" from the per-Flight GET /flights/{id} endpoint
    without one request per flight - that N+1 pattern does not scale past a
    handful of flights per job. This endpoint does the equivalent join
    once, in two queries total regardless of how many flights the job has
    (a flights query, then a single flight_source_links+FlightSourceFile
    join for all of them), and returns only the fields the Job page
    actually renders - not the full FlightDetailResponse shape.

    Paginated (limit/offset, matching FastAPI/Query conventions already used
    elsewhere in this API) rather than assuming a job's flight count stays
    small forever - ordered most-recent-first, the order an operator cares
    about.

    No explicit job-existence check: matches the sibling
    GET /jobs/{job_id}/flight-sources endpoint's behavior below - RLS alone
    determines visibility, and a nonexistent/cross-organization job_id
    yields an empty list, not a 404 (the frontend already resolves the Job
    itself via GET /jobs/{job_id}, which does 404, before reaching this call).
    """
    flights = (
        (
            await session.execute(
                select(Flight)
                .where(Flight.job_id == job_id)
                .order_by(Flight.started_at.desc().nullslast(), Flight.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    if not flights:
        return []

    flight_ids = [f.id for f in flights]
    link_rows = (
        await session.execute(
            select(FlightSourceLink, FlightSourceFile.original_filename)
            .join(FlightSourceFile, FlightSourceFile.id == FlightSourceLink.source_file_id)
            .where(FlightSourceLink.flight_id.in_(flight_ids))
            .order_by(FlightSourceLink.role, FlightSourceLink.source_row_index)
        )
    ).all()

    links_by_flight: dict[uuid.UUID, list[FlightSourceSummary]] = {fid: [] for fid in flight_ids}
    for link, original_filename in link_rows:
        links_by_flight[link.flight_id].append(
            FlightSourceSummary(
                source_file_id=link.source_file_id,
                original_filename=original_filename,
                role=link.role,
                source_row_index=link.source_row_index,
                match_status=link.match_status,
                match_method=link.match_method,
            )
        )

    return [
        JobFlightSummary(
            id=flight.id,
            flight_type=flight.flight_type,
            aircraft_manufacturer=flight.aircraft_manufacturer,
            aircraft_model=flight.aircraft_model,
            aircraft_identifier=flight.aircraft_identifier,
            aircraft_nickname=aircraft_nickname(flight.source_specific_data),
            started_at=flight.started_at,
            result_dataset_version=flight.result_dataset_version,
            source_files=links_by_flight[flight.id],
            duration_seconds=_float_or_none(flight.duration_seconds),
            application_volume_liters=_float_or_none(flight.application_volume_liters),
            covered_area_m2=_float_or_none(flight.covered_area_m2),
            filename_timestamp=(flight.task_metadata or {}).get("filename_timestamp"),
        )
        for flight in flights
    ]


@router.get("/{job_id}/aircraft", response_model=JobAircraftResponse)
async def get_job_aircraft(
    job_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> JobAircraftResponse:
    """The aircraft that flew this job, with per-aircraft figures and the
    flights of different aircraft that overlap in time
    (docs/adr/0018-multi-aircraft-jobs.md). Recomputed on every request from
    the stored flights - nothing to keep in sync. Internal: carries
    source-reported pilot names (FLIGHT_DATA_SPEC.md §7).
    """
    await _get_job_or_404(session, job_id)
    flights = (
        (
            await session.execute(
                select(Flight)
                .where(Flight.job_id == job_id)
                .order_by(Flight.started_at.nullslast(), Flight.created_at, Flight.id)
            )
        )
        .scalars()
        .all()
    )
    summary = summarize_job_aircraft(
        [
            AircraftFlightInput(
                flight_id=f.id,
                flight_type=f.flight_type,
                manufacturer=f.aircraft_manufacturer,
                model=f.aircraft_model,
                identifier=f.aircraft_identifier,
                nickname=aircraft_nickname(f.source_specific_data),
                pilot_name=f.pilot_name,
                started_at=f.started_at,
                ended_at=f.ended_at,
                duration_seconds=_float_or_none(f.duration_seconds),
                application_volume_liters=_float_or_none(f.application_volume_liters),
                covered_area_m2=_float_or_none(f.covered_area_m2),
                filename_timestamp=(f.task_metadata or {}).get("filename_timestamp"),
                reported_local_start=(f.task_metadata or {}).get("reported_local_start"),
            )
            for f in flights
        ]
    )
    return JobAircraftResponse(
        aircraft=[
            JobAircraft(
                key=g.key,
                manufacturer=g.manufacturer,
                model=g.model,
                identifier=g.identifier,
                nicknames=g.nicknames,
                pilot_names=g.pilot_names,
                flight_ids=g.flight_ids,
                application_flight_count=g.application_flight_count,
                reconnaissance_flight_count=g.reconnaissance_flight_count,
                duration_seconds=g.duration_seconds,
                duration_unknown_flight_count=g.duration_unknown_flight_count,
                application_volume_liters=g.application_volume_liters,
                volume_unknown_flight_count=g.volume_unknown_flight_count,
                covered_area_m2=g.covered_area_m2,
                area_unknown_flight_count=g.area_unknown_flight_count,
            )
            for g in summary.aircraft
        ],
        unidentified_flight_ids=summary.unidentified_flight_ids,
        concurrent_flights=[
            JobConcurrentFlights(
                flight_a_id=p.flight_a_id,
                flight_b_id=p.flight_b_id,
                aircraft_a_key=p.aircraft_a_key,
                aircraft_b_key=p.aircraft_b_key,
                time_basis=p.time_basis.value,
                overlap_seconds=p.overlap_seconds,
                shared_pilot_name=p.shared_pilot_name,
            )
            for p in summary.concurrent_pairs
        ],
        incomparable_pair_count=summary.incomparable_pair_count,
        signals=[s.value for s in summary.signals],
    )


@router.get("/{job_id}/flight-sources", response_model=list[JobFlightSourceSummary])
async def list_job_flight_sources(
    job_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[JobFlightSourceSummary]:
    source_files = (
        (
            await session.execute(
                select(FlightSourceFile)
                .where(FlightSourceFile.job_id == job_id)
                .order_by(FlightSourceFile.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    if not source_files:
        return []

    source_file_ids = [sf.id for sf in source_files]

    # One query for every candidate ProcessingRun, instead of one query per
    # source file - reduced to the latest per file in Python below.
    all_runs = (
        (
            await session.execute(
                select(ProcessingRun)
                .where(ProcessingRun.source_file_id.in_(source_file_ids))
                .order_by(ProcessingRun.source_file_id, ProcessingRun.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    latest_run_by_file: dict[uuid.UUID, ProcessingRun] = {}
    for run in all_runs:
        latest_run_by_file.setdefault(run.source_file_id, run)  # first seen per file = latest (sorted desc)

    # Likewise, one query for every flight_source_links row across all files.
    all_links = (
        (
            await session.execute(
                select(FlightSourceLink).where(FlightSourceLink.source_file_id.in_(source_file_ids))
            )
        )
        .scalars()
        .all()
    )
    links_by_file: dict[uuid.UUID, list[FlightSourceLink]] = {sf_id: [] for sf_id in source_file_ids}
    for link in all_links:
        links_by_file[link.source_file_id].append(link)

    summaries: list[JobFlightSourceSummary] = []
    for source_file in source_files:
        latest_run = latest_run_by_file.get(source_file.id)
        links = links_by_file[source_file.id]
        # A primary (KML) file resolves to at most one flight; an enrichment
        # (XLSX) file may resolve to several rows/flights, so flight_id here
        # reflects only the primary relationship - full row-level resolution
        # is available via GET /flights/source-files/{id}/rows (ADR 0002).
        primary_flight_id = next(
            (link.flight_id for link in links if link.role.value == "primary"), None
        )
        summaries.append(
            JobFlightSourceSummary(
                source_file_id=source_file.id,
                original_filename=source_file.original_filename,
                source_format=source_file.source_format.value,
                created_at=source_file.created_at.isoformat(),
                latest_processing_run_id=latest_run.id if latest_run else None,
                latest_processing_run_status=latest_run.status.value if latest_run else None,
                flight_id=primary_flight_id,
                enrichment_row_count=sum(1 for link in links if link.role.value == "enrichment"),
                unresolved_row_count=sum(
                    1
                    for link in links
                    if link.role.value == "enrichment" and link.match_status.value != "matched"
                ),
            )
        )
    return summaries


@router.get("/{job_id}/parcel-coverage", response_model=ParcelCoverageResponse)
async def get_parcel_coverage(
    job_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> ParcelCoverageResponse:
    """How the job's application flights cover the property's current
    boundary: covered, missed, sprayed outside, covered twice
    (docs/adr/0006-parcel-coverage.md). Recomputed on every request -
    deterministic from stored data, so nothing to keep in sync.

    A missing property, boundary or application flight is a status, not an
    error: the job page tells the operator which piece is missing.
    """
    job = await _get_job_or_404(session, job_id)
    coverage = await compute_job_parcel_coverage(session, job)
    status_value = ParcelCoverageStatus(coverage.status.value)
    boundary = coverage.boundary
    if boundary is None:
        return ParcelCoverageResponse(status=status_value, property_id=job.property_id)

    pinned = {
        "status": status_value,
        "property_id": job.property_id,
        "boundary_id": boundary.id,
        "boundary_version": boundary.version,
        "boundary_source": boundary.source_type.value,
        "application_flight_count": coverage.application_flight_count,
        "other_flight_count": coverage.other_flight_count,
    }
    boundary_feature = {
        "type": "Feature",
        "properties": {"layer": "parcel_boundary", "boundary_version": boundary.version},
        "geometry": mapping(to_shape(boundary.geometry)),
    }
    result = coverage.result
    if result is None:
        return ParcelCoverageResponse(
            **pinned, map={"type": "FeatureCollection", "features": [boundary_feature]}
        )

    # Boundary last, so its outline is drawn on top of the fills.
    features = []
    for layer, geometry in (
        ("parcel_covered", result.covered_geometry),
        ("parcel_uncovered", result.uncovered_geometry),
        ("sprayed_outside", result.outside_geometry),
    ):
        if geometry is not None:
            features.append(
                {
                    "type": "Feature",
                    "properties": {
                        "layer": layer,
                        "source": "calculated",
                        "calculation_crs": result.calculation_crs,
                        "algorithm_version": result.algorithm_version,
                    },
                    "geometry": mapping(geometry),
                }
            )
    features.append(boundary_feature)

    return ParcelCoverageResponse(
        **pinned,
        parcel_area_m2=result.parcel_area_m2,
        covered_m2=result.covered_m2,
        coverage_percentage=result.coverage_percentage,
        uncovered_m2=result.uncovered_m2,
        sprayed_outside_m2=result.sprayed_outside_m2,
        overlap_m2=result.overlap_m2,
        calculation_crs=result.calculation_crs,
        algorithm_version=result.algorithm_version,
        per_flight=[
            ParcelCoverageFlight(flight_id=c.flight_id, inside_m2=c.inside_m2, outside_m2=c.outside_m2)
            for c in result.per_flight
        ],
        flights_without_coverage=result.flights_without_coverage,
        warnings=result.warnings,
        map={"type": "FeatureCollection", "features": features},
    )
