import enum
import uuid
from datetime import date, datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class JobStatus(enum.StrEnum):
    OPEN = "open"
    COMPLETED = "completed"


class Job(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin, Base):
    """The central business object (PROJECT_SPEC.md §3). customer_id/property_id
    are nullable: the job dossier is filled in progressively (PROJECT_SPEC.md §23) -
    an operator may need to create a Job before a Customer/Property is settled.
    Customer/Property management now exists (app.customers, app.properties) so
    both can be attached at creation or later.

    `status` has no reachable transition to COMPLETED yet by design: Job
    completion should reflect real operational/reporting/compliance state
    (PROJECT_SPEC.md §18), not a bare toggle, and those domains do not exist
    yet - see docs/BACKLOG.md.
    """

    __tablename__ = "jobs"

    reference: Mapped[str] = mapped_column(String(200), nullable=False)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("customers.id", ondelete="RESTRICT"), nullable=True
    )
    property_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("properties.id", ondelete="RESTRICT"), nullable=True
    )
    status: Mapped[JobStatus] = mapped_column(
        pg_enum(JobStatus, name="job_status"),
        nullable=False,
        default=JobStatus.OPEN,
        server_default=JobStatus.OPEN.value,
    )

    # --- dossier fields (PROJECT_SPEC.md §5). quote_status/documents are
    # deliberately not added: both are meaningless without the Quotes/
    # Documents domains, which do not exist yet (docs/BACKLOG.md). ---
    planned_date: Mapped[date | None] = mapped_column(nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    service_requested: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # A job without a quote is an explicit, recorded choice (PROJECT_SPEC.md
    # §8, §23; alembic 0017).
    quote_skipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    quote_skip_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
