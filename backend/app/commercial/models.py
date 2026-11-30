import enum
import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class DocumentKind(enum.StrEnum):
    QUOTE = "quote"
    INVOICE = "invoice"


class QuoteStatus(enum.StrEnum):
    DRAFT = "draft"
    SENT = "sent"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    CANCELLED = "cancelled"


class InvoiceStatus(enum.StrEnum):
    DRAFT = "draft"
    ISSUED = "issued"
    PAID = "paid"
    CANCELLED = "cancelled"


class AreaBasis(enum.StrEnum):
    """Where an invoice's area came from (PROJECT_SPEC.md §17: open which is
    right, so the choice is recorded)."""

    QUOTED = "quoted"
    EXECUTED = "executed"
    MANUAL = "manual"


class DocumentCounter(Base):
    __tablename__ = "document_counters"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="RESTRICT"), primary_key=True
    )
    kind: Mapped[DocumentKind] = mapped_column(
        pg_enum(DocumentKind, name="commercial_document_kind"), primary_key=True
    )
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer, nullable=False)


class _CommercialDocument(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin):
    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    number: Mapped[str | None] = mapped_column(String(30), nullable=True)
    issue_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="EUR", server_default="EUR")
    lines: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    parties: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    subtotal_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    vat_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    total_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    pdf_storage_key: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pdf_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class Quote(_CommercialDocument, Base):
    """PROJECT_SPEC.md §8; docs/adr/0010-quotes-invoices.md. Frozen once
    sent (trigger, alembic 0017); a changed offer is a new quote."""

    __tablename__ = "quotes"

    status: Mapped[QuoteStatus] = mapped_column(
        pg_enum(QuoteStatus, name="quote_status"), nullable=False, default=QuoteStatus.DRAFT
    )
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    terms: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Invoice(_CommercialDocument, Base):
    """PROJECT_SPEC.md §17; docs/adr/0010-quotes-invoices.md. Numbered
    consecutively and frozen when issued; corrected by a credit invoice."""

    __tablename__ = "invoices"

    status: Mapped[InvoiceStatus] = mapped_column(
        pg_enum(InvoiceStatus, name="invoice_status"), nullable=False, default=InvoiceStatus.DRAFT
    )
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    quote_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("quotes.id", ondelete="RESTRICT"), nullable=True
    )
    area_basis: Mapped[str | None] = mapped_column(String(20), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set on a credit invoice: the invoice it corrects (alembic 0019). Its
    # totals are stored negative.
    credits_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("invoices.id", ondelete="RESTRICT"), nullable=True
    )

    @property
    def is_credit(self) -> bool:
        return self.credits_invoice_id is not None
