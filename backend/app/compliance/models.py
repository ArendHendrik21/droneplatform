"""Operator statements about compliance rules (alembic 0021; docs/adr/0013)."""

import enum
import uuid

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class ComplianceOutcome(enum.StrEnum):
    VERIFIED = "verified"
    NOT_APPLICABLE = "not_applicable"
    REOPENED = "reopened"


class ComplianceVerification(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin, Base):
    """Append-only: the latest row per job and rule is the current state."""

    __tablename__ = "compliance_verifications"

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False
    )
    rule_id: Mapped[str] = mapped_column(String(80), nullable=False)
    rule_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    outcome: Mapped[ComplianceOutcome] = mapped_column(
        pg_enum(ComplianceOutcome, name="compliance_outcome"), nullable=False
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="RESTRICT"), nullable=True
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
