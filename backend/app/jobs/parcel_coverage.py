"""Load what parcel coverage needs for one job and run the calculation
(docs/adr/0006-parcel-coverage.md). Shared by GET /jobs/{id}/parcel-coverage
and Application record prefill, so both use the same figures."""

import enum
from dataclasses import dataclass

from geoalchemy2.shape import to_shape
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.flights.normalization.models import Flight, FlightType
from app.geospatial.parcel_coverage import (
    FlightCoverageInput,
    ParcelCoverageResult,
    analyze_parcel_coverage,
)
from app.jobs.models import Job
from app.properties import service as boundary_service
from app.properties.models import PropertyBoundary


class JobParcelCoverageStatus(enum.StrEnum):
    OK = "ok"
    NO_PROPERTY = "no_property"
    NO_BOUNDARY = "no_boundary"
    NO_APPLICATION_FLIGHTS = "no_application_flights"


@dataclass(slots=True)
class JobParcelCoverage:
    status: JobParcelCoverageStatus
    boundary: PropertyBoundary | None = None
    application_flight_count: int = 0
    other_flight_count: int = 0
    result: ParcelCoverageResult | None = None


async def compute_job_parcel_coverage(session: AsyncSession, job: Job) -> JobParcelCoverage:
    if job.property_id is None:
        return JobParcelCoverage(JobParcelCoverageStatus.NO_PROPERTY)
    boundary = await boundary_service.get_current_boundary(session, property_id=job.property_id)
    if boundary is None:
        return JobParcelCoverage(JobParcelCoverageStatus.NO_BOUNDARY)

    flights = (await session.execute(select(Flight).where(Flight.job_id == job.id))).scalars().all()
    application = [f for f in flights if f.flight_type == FlightType.APPLICATION]
    coverage = JobParcelCoverage(
        JobParcelCoverageStatus.NO_APPLICATION_FLIGHTS,
        boundary=boundary,
        application_flight_count=len(application),
        other_flight_count=len(flights) - len(application),
    )
    if not application:
        return coverage

    coverage.status = JobParcelCoverageStatus.OK
    coverage.result = analyze_parcel_coverage(
        parcel_wgs84=to_shape(boundary.geometry),
        flights=[
            FlightCoverageInput(
                flight_id=f.id,
                coverage_wgs84=to_shape(f.coverage_geometry) if f.coverage_geometry is not None else None,
                clipped_to_source_boundary=f.field_boundary_geometry is not None,
            )
            for f in application
        ],
    )
    return coverage
