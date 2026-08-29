import uuid

from pydantic import BaseModel, ConfigDict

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
