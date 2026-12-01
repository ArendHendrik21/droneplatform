import enum
import uuid
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Table, Text, func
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
    would not say what it is about."""

    OBSERVATIONS = "observations"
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
    # The language this version is written in (docs/adr/0020).
    language: Mapped[str] = mapped_column(String(2), nullable=False, default="nl", server_default="nl")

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


class ReportDeliveryChannel(enum.StrEnum):
    """How a report version reached the customer (PROJECT_SPEC.md §15).
    SHARE_LINK is the only channel the platform itself serves; the other
    two record a delivery the operator made outside the platform."""

    SHARE_LINK = "share_link"
    PDF_SENT_BY_OPERATOR = "pdf_sent_by_operator"
    HANDED_OVER = "handed_over"


class ReportDelivery(UUIDPrimaryKeyMixin, OrganizationOwnedMixin, Base):
    """The recorded delivery of one report version (PROJECT_SPEC.md §15;
    docs/adr/0008-report-delivery.md). What was delivered, to whom, how and
    when is never changed after insert - only the opened and revoked
    columns may be updated (column grants, alembic 0015)."""

    __tablename__ = "report_deliveries"

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    report_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("customer_reports.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    report_version: Mapped[int] = mapped_column(Integer, nullable=False)
    pdf_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    channel: Mapped[ReportDeliveryChannel] = mapped_column(
        pg_enum(ReportDeliveryChannel, name="report_delivery_channel"), nullable=False
    )
    recipient: Mapped[str] = mapped_column(String(320), nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    link_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    open_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


# Insert-only for the application role (alembic 0015): it cannot read this
# table back, so it is used through Core inserts, not as a mapped class.
report_link_tokens = Table(
    "report_link_tokens",
    Base.metadata,
    Column("token_sha256", String(64), primary_key=True),
    Column("delivery_id", UUID(as_uuid=True), ForeignKey("report_deliveries.id"), nullable=False),
    Column("organization_id", UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False),
)
