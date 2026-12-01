"""What an upload produced (docs/BACKLOG.md "Eerste upload als eerste
minuut"; docs/adr/0014-intake-summary.md).

GET /jobs/{id}/intake?since=... summarises the source files uploaded since a
moment: how far processing is, what the flights say (count, types, days,
aircraft, products, volume), the parcel coverage of the job, and what the
dossier still lacks (the open completion points). Missing values stay
missing: an unknown volume is not 0 (ARCHITECTURE.md §2.4).
"""

import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.flights.ingestion.models import FlightSourceFile
from app.flights.normalization.models import Flight, FlightSourceLink, FlightType
from app.jobs import completion
from app.jobs.models import Job
from app.jobs.parcel_coverage import compute_job_parcel_coverage
from app.processing.models import ProcessingRun, ProcessingRunStatus
from app.shared.db import get_db_session

router = APIRouter(tags=["intake"])


class IntakeFile(BaseModel):
    id: uuid.UUID
    original_filename: str
    status: str  # pending | running | succeeded | failed | duplicate
    message: str | None


class IntakeFlights(BaseModel):
    count: int
    application: int
    reconnaissance: int
    other: int
    first_day: date | None
    last_day: date | None
    days_from_file_names: bool  # DJI: date only in the file name, not verified
    aircraft: list[str]
    products: list[str]
    volume_liters: float | None  # None when no flight reports a volume
    flights_without_volume: int
    flight_ids: list[uuid.UUID]


class IntakeCoverage(BaseModel):
    status: str
    parcel_area_m2: float | None
    covered_m2: float | None
    coverage_percentage: float | None


class IntakeOpenPoint(BaseModel):
    code: str
    label: str
    text: str


class IntakeSummary(BaseModel):
    job_id: uuid.UUID
    since: datetime
    done: bool  # no file still pending or running
    files: list[IntakeFile]
    flights: IntakeFlights
    coverage: IntakeCoverage
    open_points: list[IntakeOpenPoint]


def _run_message(run: ProcessingRun | None) -> str | None:
    if run is None or not run.error:
        return None
    error = run.error
    if isinstance(error, dict):
        return str(error.get("message") or error.get("detail") or error.get("code") or "Processing failed")
    return str(error)


@router.get("/jobs/{job_id}/intake", response_model=IntakeSummary)
async def intake_summary(
    job_id: uuid.UUID,
    since: datetime = Query(...),
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> IntakeSummary:
    job = (await session.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")

    files = (
        (
            await session.execute(
                select(FlightSourceFile)
                .where(FlightSourceFile.job_id == job.id, FlightSourceFile.created_at >= since)
                .order_by(FlightSourceFile.created_at)
            )
        )
        .scalars()
        .all()
    )
    file_ids = [f.id for f in files]
    latest: dict[uuid.UUID, ProcessingRun] = {}
    flight_ids: set[uuid.UUID] = set()
    if file_ids:
        runs = (
            (
                await session.execute(
                    select(ProcessingRun)
                    .where(ProcessingRun.source_file_id.in_(file_ids))
                    .order_by(ProcessingRun.source_file_id, ProcessingRun.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        for run in runs:
            latest.setdefault(run.source_file_id, run)
        links = (
            (
                await session.execute(
                    select(FlightSourceLink).where(FlightSourceLink.source_file_id.in_(file_ids))
                )
            )
            .scalars()
            .all()
        )
        flight_ids = {link.flight_id for link in links}

    intake_files = []
    for f in files:
        run = latest.get(f.id)
        if f.duplicate_of_file_id is not None and run is None:
            file_status, message = "duplicate", "Already uploaded earlier; not read again"
        elif run is None:
            file_status, message = "pending", None
        else:
            file_status, message = run.status.value, _run_message(run)
        intake_files.append(
            IntakeFile(id=f.id, original_filename=f.original_filename, status=file_status, message=message)
        )
    done = all(
        f.status not in (ProcessingRunStatus.PENDING.value, ProcessingRunStatus.RUNNING.value)
        for f in intake_files
    )

    flights = (
        (await session.execute(select(Flight).where(Flight.id.in_(flight_ids)))).scalars().all()
        if flight_ids
        else []
    )
    days: set[date] = set()
    from_file_names = False
    for flight in flights:
        if flight.started_at is not None:
            days.add(flight.started_at.date())
            continue
        stamp = (flight.task_metadata or {}).get("filename_timestamp")
        if isinstance(stamp, str) and len(stamp) >= 10:
            try:
                days.add(date.fromisoformat(stamp[:10]))
                from_file_names = True
            except ValueError:
                pass
    volumes = [float(f.application_volume_liters) for f in flights if f.application_volume_liters is not None]
    aircraft = sorted(
        {
            " ".join(p for p in (f.aircraft_manufacturer, f.aircraft_model) if p)
            or (f.aircraft_identifier or "")
            for f in flights
        }
        - {""}
    )
    summary_flights = IntakeFlights(
        count=len(flights),
        application=sum(1 for f in flights if f.flight_type == FlightType.APPLICATION),
        reconnaissance=sum(1 for f in flights if f.flight_type == FlightType.RECONNAISSANCE),
        other=sum(
            1 for f in flights if f.flight_type not in (FlightType.APPLICATION, FlightType.RECONNAISSANCE)
        ),
        first_day=min(days) if days else None,
        last_day=max(days) if days else None,
        days_from_file_names=from_file_names,
        aircraft=aircraft,
        products=sorted({f.application_product for f in flights if f.application_product}),
        volume_liters=round(sum(volumes), 3) if volumes else None,
        flights_without_volume=sum(1 for f in flights if f.application_volume_liters is None),
        flight_ids=sorted(f.id for f in flights),
    )

    coverage = await compute_job_parcel_coverage(session, job)
    result = coverage.result
    summary_coverage = IntakeCoverage(
        status=coverage.status.value,
        parcel_area_m2=result.parcel_area_m2 if result else None,
        covered_m2=result.covered_m2 if result else None,
        coverage_percentage=result.coverage_percentage if result else None,
    )

    checks = await completion.evaluate(session, job)
    open_points = [
        IntakeOpenPoint(code=c.code, label=c.label, text=c.text)
        for c in checks
        if c.state == completion.CheckState.OPEN
    ]
    return IntakeSummary(
        job_id=job.id,
        since=since,
        done=done,
        files=intake_files,
        flights=summary_flights,
        coverage=summary_coverage,
        open_points=open_points,
    )
