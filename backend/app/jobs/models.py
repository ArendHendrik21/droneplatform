import enum
import uuid

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class JobStatus(enum.StrEnum):
    OPEN = "open"
    COMPLETED = "completed"


class Job(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin, Base):
    """The central business object (PROJECT_SPEC.md §3). customer_id/property_id
    are nullable: the job dossier is filled in progressively (PROJECT_SPEC.md §23),
    and full customer/property management is a later milestone
    (PROJECT_SPEC.md §24) - but a Flight always belongs to a Job
    (ARCHITECTURE.md §12), so Job must exist ahead of that milestone.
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
