import enum
import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict

from app.compliance.rules import WorkType
from app.flights.normalization.models import FlightType
from app.flights.schemas import FlightSourceSummary
from app.jobs.models import JobStatus


class JobCreateRequest(BaseModel):
    reference: str
    customer_id: uuid.UUID | None = None
    property_id: uuid.UUID | None = None
    planned_date: date | None = None
    notes: str | None = None
    service_requested: str | None = None


class JobUpdateRequest(BaseModel):
    """PATCH-style partial update - fields omitted from the request body are
    left unchanged (see CustomerUpdateRequest for the same convention)."""

    reference: str | None = None
    customer_id: uuid.UUID | None = None
    property_id: uuid.UUID | None = None
    planned_date: date | None = None
    notes: str | None = None
    service_requested: str | None = None
    work_type: WorkType | None = None


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    reference: str
    customer_id: uuid.UUID | None
    property_id: uuid.UUID | None
    # Denormalized display names, not a nested CustomerResponse/PropertyResponse -
    # this is a narrow projection for the Job list/detail view (same convention
    # as JobFlightSummary below), not the customer/property management surface.
    customer_name: str | None = None
    property_name: str | None = None
    status: JobStatus
    planned_date: date | None
    notes: str | None
    service_requested: str | None
    work_type: WorkType | None = None
    created_at: datetime


class JobFlightSourceSummary(BaseModel):
    source_file_id: uuid.UUID
    original_filename: str
    source_format: str
    created_at: str
    latest_processing_run_id: uuid.UUID | None
    latest_processing_run_status: str | None
    # The flight this file is the PRIMARY source for, if any (ADR 0002) - an
    # enrichment (XLSX) file may instead resolve to several flights, one per
    # row; see GET /flights/source-files/{id}/rows for that detail.
    flight_id: uuid.UUID | None
    enrichment_row_count: int = 0
    unresolved_row_count: int = 0


class JobFlightSummary(BaseModel):
    """One row of GET /jobs/{job_id}/flights - the aggregate endpoint behind
    the Job page's flight list (see that endpoint's docstring for why it
    exists). Deliberately narrow: only what the Job page actually renders,
    not the full FlightDetailResponse - source_files reuses the same
    FlightSourceSummary shape FlightDetailResponse already uses (ADR 0002),
    not a third source-file shape.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    flight_type: FlightType
    aircraft_manufacturer: str | None
    aircraft_model: str | None
    started_at: datetime | None
    result_dataset_version: int
    source_files: list[FlightSourceSummary]
    # The figures an operator scans a flight list for. covered_area_m2 is
    # per flight (calculated); the job's area within the parcel is
    # GET /jobs/{id}/parcel-coverage, which does not double-count overlap.
    duration_seconds: float | None = None
    application_volume_liters: float | None = None
    covered_area_m2: float | None = None
    # DJI AGMS puts the flight time only in the file name, in a zone that is
    # not established (docs/BACKLOG.md item 4): shown as such, never as
    # started_at.
    filename_timestamp: str | None = None


class ParcelCoverageStatus(enum.StrEnum):
    """Why a parcel coverage result is or is not available - the page shows
    the operator what to do next instead of an empty number."""

    OK = "ok"
    NO_PROPERTY = "no_property"
    NO_BOUNDARY = "no_boundary"
    NO_APPLICATION_FLIGHTS = "no_application_flights"


class ParcelCoverageFlight(BaseModel):
    flight_id: uuid.UUID
    inside_m2: float
    outside_m2: float


class ParcelCoverageResponse(BaseModel):
    """GET /jobs/{job_id}/parcel-coverage (docs/adr/0006-parcel-coverage.md).
    Calculated on request from the stored flight coverage and the property's
    current boundary version; `boundary_id`/`boundary_version` pin which
    boundary the figures belong to. All areas in m² (FLIGHT_DATA_SPEC.md §9).
    """

    status: ParcelCoverageStatus
    property_id: uuid.UUID | None = None
    boundary_id: uuid.UUID | None = None
    boundary_version: int | None = None
    boundary_source: str | None = None
    application_flight_count: int = 0
    other_flight_count: int = 0
    parcel_area_m2: float | None = None
    covered_m2: float | None = None
    coverage_percentage: float | None = None
    uncovered_m2: float | None = None
    sprayed_outside_m2: float | None = None
    overlap_m2: float | None = None
    calculation_crs: str | None = None
    algorithm_version: int | None = None
    per_flight: list[ParcelCoverageFlight] = []
    flights_without_coverage: list[uuid.UUID] = []
    warnings: list[str] = []
    # MapLibre FeatureCollection: parcel_boundary, parcel_covered,
    # parcel_uncovered, sprayed_outside - only layers with data.
    map: dict = {}
