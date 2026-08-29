import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import get_request_context
from app.flights.ingestion.models import FlightSourceFile
from app.flights.normalization.models import Flight, FlightSourceLink
from app.flights.schemas import FlightSourceSummary
from app.jobs.models import Job
from app.jobs.schemas import JobCreateRequest, JobFlightSourceSummary, JobFlightSummary, JobResponse
from app.processing.models import ProcessingRun
from app.shared.db import get_db_session

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=list[JobResponse])
async def list_jobs(
    context: RequestContext = Depends(get_request_context),
    session: AsyncSession = Depends(get_db_session),
) -> list[Job]:
    result = await session.execute(select(Job).order_by(Job.created_at.desc()).limit(100))
    return list(result.scalars().all())


@router.post("", response_model=JobResponse, status_code=status.HTTP_201_CREATED)
async def create_job(
    payload: JobCreateRequest,
    context: RequestContext = Depends(get_request_context),
    session: AsyncSession = Depends(get_db_session),
) -> Job:
    job = Job(organization_id=context.organization_id, reference=payload.reference)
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
    return job


@router.get("/{job_id}", response_model=JobResponse)
async def get_job(
    job_id: uuid.UUID,
    context: RequestContext = Depends(get_request_context),
    session: AsyncSession = Depends(get_db_session),
) -> Job:
    job = await session.get(Job, job_id)
    if job is None:
        # RLS already guarantees this can never return another organization's
        # job (ARCHITECTURE.md §13) - a missing row and a cross-tenant row look
        # identical here on purpose (SECURITY.md §16: safe error messages).
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return job


@router.get("/{job_id}/flights", response_model=list[JobFlightSummary])
async def list_job_flights(
    job_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    context: RequestContext = Depends(get_request_context),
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
            aircraft_manufacturer=flight.aircraft_manufacturer,
            aircraft_model=flight.aircraft_model,
            started_at=flight.started_at,
            result_dataset_version=flight.result_dataset_version,
            source_files=links_by_flight[flight.id],
        )
        for flight in flights
    ]


@router.get("/{job_id}/flight-sources", response_model=list[JobFlightSourceSummary])
async def list_job_flight_sources(
    job_id: uuid.UUID,
    context: RequestContext = Depends(get_request_context),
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
