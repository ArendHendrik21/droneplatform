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
    flight_id: uuid.UUID | None
