import enum
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base, OrganizationOwnedMixin, UUIDPrimaryKeyMixin, pg_enum


class OrganizationExportStatus(enum.StrEnum):
    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"


class OrganizationExport(UUIDPrimaryKeyMixin, OrganizationOwnedMixin, Base):
    """One export of the whole organization (docs/adr/0019-organization-export.md).
    Only the columns the task fills in may change (column grants, alembic 0024)."""

    __tablename__ = "organization_exports"

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[OrganizationExportStatus] = mapped_column(
        pg_enum(OrganizationExportStatus, name="organization_export_status"),
        nullable=False,
        default=OrganizationExportStatus.PENDING,
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    storage_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    summary: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
