import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.reports.models import CustomerReportStatus, ReportSection


class ExcludedSection(BaseModel):
    section: ReportSection
    # Internal: why the operator left the section out. Stored on the report
    # row, never printed in the customer report itself.
    reason: str | None = Field(default=None, max_length=500)


class CustomerReportCreateRequest(BaseModel):
    excluded_sections: list[ExcludedSection] = Field(default_factory=list)
    operator_note: str | None = Field(default=None, max_length=4000)

    @field_validator("excluded_sections")
    @classmethod
    def _unique_sections(cls, value: list[ExcludedSection]) -> list[ExcludedSection]:
        seen = [entry.section for entry in value]
        if len(seen) != len(set(seen)):
            raise ValueError("each section can be excluded only once")
        return value

    @field_validator("operator_note")
    @classmethod
    def _blank_note_is_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class CustomerReportSummary(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    version: int
    status: CustomerReportStatus
    excluded_sections: list[ExcludedSection]
    operator_note: str | None
    created_at: datetime
    created_by_user_id: uuid.UUID | None
    generated_at: datetime | None
    pdf_sha256: str | None
    pdf_size_bytes: int | None
    processing_run_id: uuid.UUID | None
    error: dict | None


class CustomerReportDetail(CustomerReportSummary):
    snapshot: dict | None
