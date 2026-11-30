"""Documents (PROJECT_SPEC.md §16; alembic 0020; docs/adr/0012-documents.md)."""

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class DocumentKind(enum.StrEnum):
    AUTHORIZATION = "authorization"
    OPERATOR_REGISTRATION = "operator_registration"
    CERTIFICATE = "certificate"
    INSURANCE = "insurance"
    NOTIFICATION = "notification"
    SUBSIDY = "subsidy"
    PRODUCT_LABEL = "product_label"
    CUSTOMER_PROVIDED = "customer_provided"
    OTHER = "other"


# Kinds whose validity matters for the work: an expired one is an open point
# when a job is completed (docs/adr/0011, 0012).
VALIDITY_KINDS = (
    DocumentKind.AUTHORIZATION,
    DocumentKind.OPERATOR_REGISTRATION,
    DocumentKind.CERTIFICATE,
    DocumentKind.INSURANCE,
)


class Document(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin, Base):
    """One version of one document. The file never changes."""

    __tablename__ = "documents"

    customer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("customers.id", ondelete="RESTRICT"), nullable=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=True
    )
    kind: Mapped[DocumentKind] = mapped_column(pg_enum(DocumentKind, name="document_kind"), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    issued_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    uploaded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )

    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=True
    )
    superseded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=True
    )
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    withdrawn_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    withdrawn_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    @property
    def is_current(self) -> bool:
        return self.superseded_by_id is None and self.withdrawn_at is None
