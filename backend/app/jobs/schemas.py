import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.flights.schemas import FlightSourceSummary
from app.jobs.models import JobStatus


class JobCreateRequest(BaseModel):
    reference: str


class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    reference: str
    customer_id: uuid.UUID | None
    property_id: uuid.UUID | None
    status: JobStatus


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
    aircraft_manufacturer: str | None
    aircraft_model: str | None
    started_at: datetime | None
    result_dataset_version: int
    source_files: list[FlightSourceSummary]
