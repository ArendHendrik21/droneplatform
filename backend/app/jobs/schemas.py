import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict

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
