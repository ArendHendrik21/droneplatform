import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.flights.ingestion.models import SourceFormat
from app.flights.normalization.models import (
    DerivationType,
    FlightSourceMatchStatus,
    FlightSourceRole,
    FlightType,
)
from app.processing.models import FlightProcessingStage, ProcessingRunStatus


class ProcessingRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_type: str
    status: ProcessingRunStatus
    stage: FlightProcessingStage | None
    attempt: int
    max_attempts: int
    error: dict | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class UploadWarning(BaseModel):
    code: str
    message: str
    other_job_ids: list[uuid.UUID] = []


class FlightUploadResponse(BaseModel):
    source_file_id: uuid.UUID
    processing_run: ProcessingRunResponse
    warnings: list[UploadWarning] = []


class FlightReprocessResponse(BaseModel):
    """Response for POST /flights/{flight_id}/reprocess (FLIGHT_DATA_SPEC.md §17) -
    mirrors FlightUploadResponse's shape since it is the same underlying
    ProcessingRun-creation mechanism, just against an already-stored source
    file rather than a freshly uploaded one.
    """

    flight_id: uuid.UUID
    source_file_id: uuid.UUID
    processing_run: ProcessingRunResponse


class FlightSourceSummary(BaseModel):
    """One flight_source_links row - which file(s) produced/enriched this
    flight (ADR 0002). Internal/operator view only.
    """

    source_file_id: uuid.UUID
    original_filename: str
    role: FlightSourceRole
    source_row_index: int
    match_status: FlightSourceMatchStatus
    match_method: str | None


class FlightDetailResponse(BaseModel):
    # Every optional field below is `null`, never 0 or "", when the source
    # genuinely does not contain it (FLIGHT_DATA_SPEC.md §20) - the frontend
    # renders null as "Not available in uploaded flight data", not as zero.
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_id: uuid.UUID
    flight_type: FlightType
    source_format: SourceFormat
    parser_version: str
    result_dataset_version: int
    source_files: list[FlightSourceSummary]

    aircraft_manufacturer: str | None
    aircraft_model: str | None
    aircraft_identifier: str | None
    # Source-reported pilot identity - personal data (SECURITY.md §22).
    # Internal/operator view only; never present in FlightExportResponse-shaped
    # customer-facing output (app/api/v1/flights.py export_flight()).
    pilot_name: str | None

    started_at: datetime | None
    # DJI task files carry the time only in the file name, in a zone the
    # file does not state - shown marked as such, never used as started_at.
    filename_timestamp: str | None = None
    ended_at: datetime | None
    duration_seconds: float | None

    task_type: str | None

    application_product: str | None
    application_dosage_value: float | None
    application_dosage_unit: str | None
    application_volume_liters: float | None

    field_area_m2: float | None
    covered_area_m2: float | None
    coverage_percentage: float | None
    uncovered_area_m2: float | None
    calculation_crs: str | None

    has_route: bool
    has_field_boundary: bool
    has_coverage: bool

    quality_warnings: list[str]


class AttachEnrichmentRowRequest(BaseModel):
    flight_id: uuid.UUID


class FlightSourceLinkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_file_id: uuid.UUID
    flight_id: uuid.UUID | None
    role: FlightSourceRole
    source_row_index: int
    match_status: FlightSourceMatchStatus
    match_method: str | None
    match_candidate_flight_ids: list[str] | None
    raw_row_data: dict | None


class ProvenanceEntryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    field_name: str
    derivation_type: DerivationType
    source_format: str | None
    source_field: str | None
    source_value: str | None
    source_unit: str | None
    normalized_value: str | None
    normalized_unit: str | None
    calculation_method: str | None
    calculation_version: int | None
    calculation_crs: str | None
    parser_version: str | None
    created_at: datetime


class FlightTypeUpdateRequest(BaseModel):
    """PUT /flights/{flight_id}/flight-type - the operator's choice."""

    flight_type: FlightType
