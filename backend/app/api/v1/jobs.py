import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import get_request_context
from app.flights.ingestion.models import FlightSourceFile
from app.flights.normalization import linking
from app.jobs.models import Job
from app.jobs.schemas import JobCreateRequest, JobFlightSourceSummary, JobResponse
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

    summaries: list[JobFlightSourceSummary] = []
    for source_file in source_files:
        latest_run = (
            (
                await session.execute(
                    select(ProcessingRun)
                    .where(ProcessingRun.source_file_id == source_file.id)
                    .order_by(ProcessingRun.created_at.desc())
                    .limit(1)
                )
            )
            .scalars()
            .first()
        )
        # A primary (KML) file resolves to at most one flight; an enrichment
        # (XLSX) file may resolve to several rows/flights, so flight_id here
        # reflects only the primary relationship - full row-level resolution
        # is available via GET /flights/source-files/{id}/rows (ADR 0002).
        links = await linking.list_links_for_source_file(session, source_file_id=source_file.id)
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
