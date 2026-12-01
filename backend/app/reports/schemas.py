import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.reports.models import CustomerReportStatus, ReportDeliveryChannel, ReportSection


class ExcludedSection(BaseModel):
    section: ReportSection
    # Internal: why the operator left the section out. Stored on the report
    # row, never printed in the customer report itself.
    reason: str | None = Field(default=None, max_length=500)


class CustomerReportCreateRequest(BaseModel):
    excluded_sections: list[ExcludedSection] = Field(default_factory=list)
    operator_note: str | None = Field(default=None, max_length=4000)
    # Omitted: the customer's report language, else Dutch.
    language: Literal["nl", "en", "it", "de"] | None = None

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
    language: str
    created_at: datetime
    created_by_user_id: uuid.UUID | None
    generated_at: datetime | None
    pdf_sha256: str | None
    pdf_size_bytes: int | None
    processing_run_id: uuid.UUID | None
    error: dict | None


class CustomerReportDetail(CustomerReportSummary):
    snapshot: dict | None


class ReportDeliveryCreateRequest(BaseModel):
    channel: ReportDeliveryChannel
    recipient: str = Field(min_length=1, max_length=320)
    note: str | None = Field(default=None, max_length=1000)
    # For a delivery the operator made outside the platform (PDF e-mailed,
    # handed over): when it happened. A share link is sent now.
    sent_at: datetime | None = None
    # Share links only: how long the link works (SECURITY.md §12: short-lived).
    link_valid_days: int = Field(default=14, ge=1, le=30)

    @field_validator("recipient")
    @classmethod
    def _strip_recipient(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("recipient must not be blank")
        return value

    @field_validator("sent_at")
    @classmethod
    def _aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("sent_at must include a time zone")
        return value


class ReportDeliveryResponse(BaseModel):
    id: uuid.UUID
    report_id: uuid.UUID
    job_id: uuid.UUID
    report_version: int
    pdf_sha256: str
    channel: ReportDeliveryChannel
    recipient: str
    note: str | None
    sent_at: datetime
    link_expires_at: datetime | None
    link_status: str | None  # active / expired / revoked; None for other channels
    opened_at: datetime | None
    last_opened_at: datetime | None
    open_count: int
    revoked_at: datetime | None
    created_by_user_id: uuid.UUID | None
    created_at: datetime


class ReportDeliveryCreated(ReportDeliveryResponse):
    # The share link, returned once: only its SHA-256 is stored, so it cannot
    # be shown again. A new link is a new delivery.
    link_url: str | None
