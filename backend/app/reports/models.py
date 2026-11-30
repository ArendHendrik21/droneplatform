import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class CustomerReportStatus(enum.StrEnum):
    GENERATING = "generating"
    READY = "ready"
    FAILED = "failed"


class ReportSection(enum.StrEnum):
    """The sections of a customer report (PROJECT_SPEC.md §15) the operator
    may leave out. The job header is always present: a report without it
    would not say what it is about. Observations are not listed: that
    domain does not exist yet, so the report has no such section."""

    FLIGHTS = "flights"
    FIELD = "field"
    COVERAGE = "coverage"
    APPLICATION = "application"
    DATA_QUALITY = "data_quality"


class CustomerReport(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin, Base):
    """One version of the customer report for a job (PROJECT_SPEC.md §15;
    docs/adr/0007-customer-report.md).

    `snapshot` is the frozen content: every value the report shows, taken
    from stored job data at generation time. The PDF is rendered from the
    snapshot only, and the web preview shows the same snapshot, so the two
    can never disagree. Once the snapshot is written the row is frozen
    (database trigger, alembic 0014); a correction is a new version.
    """

    __tablename__ = "customer_reports"

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[CustomerReportStatus] = mapped_column(
        pg_enum(CustomerReportStatus, name="customer_report_status"),
        nullable=False,
        default=CustomerReportStatus.GENERATING,
        server_default=CustomerReportStatus.GENERATING.value,
    )

    excluded_sections: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    operator_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    snapshot: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    snapshot_schema_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pdf_storage_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pdf_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pdf_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    processing_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("processing_runs.id", ondelete="SET NULL"), nullable=True
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
