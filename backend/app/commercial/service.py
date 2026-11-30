"""Quotes, invoices and the quoted / executed / invoiced comparison
(PROJECT_SPEC.md §8, §17, §18; docs/adr/0010-quotes-invoices.md)."""

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.commercial.lines import area_m2, parse_lines, totals
from app.commercial.models import (
    DocumentCounter,
    DocumentKind,
    Invoice,
    InvoiceStatus,
    Quote,
    QuoteStatus,
)
from app.customers.models import Customer
from app.jobs.models import Job
from app.jobs.parcel_coverage import compute_job_parcel_coverage
from app.organizations.models import Organization

NUMBER_PREFIX = {DocumentKind.QUOTE: "O", DocumentKind.INVOICE: "F"}

# A difference above this share between quoted, executed and invoiced area
# is flagged on the job (PROJECT_SPEC.md §18). A warning, never a blocker.
DIFFERENCE_TOLERANCE = Decimal("0.02")


class MissingBillingDetailsError(ValueError):
    pass


async def next_number(
    session: AsyncSession, *, organization_id: uuid.UUID, kind: DocumentKind, year: int
) -> str:
    """The next consecutive number for this organization, kind and year,
    e.g. F-2026-0001. Taken under a row lock in the caller's transaction:
    if that transaction rolls back, so does the number, so issued invoice
    numbers have no gaps."""
    statement = (
        pg_insert(DocumentCounter)
        .values(organization_id=organization_id, kind=kind, year=year, last_number=1)
        .on_conflict_do_update(
            index_elements=[DocumentCounter.organization_id, DocumentCounter.kind, DocumentCounter.year],
            set_={"last_number": DocumentCounter.last_number + 1},
        )
        .returning(DocumentCounter.last_number)
    )
    number = (await session.execute(statement)).scalar_one()
    return f"{NUMBER_PREFIX[kind]}-{year}-{number:04d}"


_SENDER_REQUIRED = ("legal_name", "address_line", "postal_code", "city", "kvk_number", "vat_number")
_SENDER_REQUIRED_INVOICE = (*_SENDER_REQUIRED, "iban")


def missing_sender_fields(organization: Organization, *, for_invoice: bool) -> list[str]:
    required = _SENDER_REQUIRED_INVOICE if for_invoice else _SENDER_REQUIRED
    return [f for f in required if not getattr(organization, f)]


def parties_snapshot(
    organization: Organization, customer: Customer | None, job: Job, property_name: str | None
) -> dict:
    """Sender, addressee and the job as they are now, frozen into the document."""
    return {
        "job": {"reference": job.reference, "property_name": property_name},
        "sender": {
            "name": organization.legal_name or organization.name,
            "address_line": organization.address_line,
            "postal_code": organization.postal_code,
            "city": organization.city,
            "country_code": organization.country_code or "NL",
            "kvk_number": organization.kvk_number,
            "vat_number": organization.vat_number,
            "iban": organization.iban,
        },
        "customer": None
        if customer is None
        else {
            "name": customer.name,
            "address_line": customer.billing_address_line,
            "postal_code": customer.billing_postal_code,
            "city": customer.billing_city,
            "country_code": customer.billing_country_code,
            "vat_number": customer.vat_number,
            "email": customer.contact_email,
        },
    }


def sign(document: Quote | Invoice) -> int:
    """-1 for a credit invoice: its lines are written as on the invoice it
    corrects, its totals and area count negative."""
    return -1 if isinstance(document, Invoice) and document.is_credit else 1


def apply_lines(document: Quote | Invoice, raw_lines: list[dict]) -> None:
    lines = parse_lines(raw_lines)
    document.lines = [line.as_json() for line in lines]
    result = totals(lines)
    factor = sign(document)
    document.subtotal_cents = factor * result.subtotal_cents
    document.vat_cents = factor * result.vat_cents
    document.total_cents = factor * result.total_cents


def signed_area_m2(document: Quote | Invoice) -> Decimal | None:
    area = area_m2(parse_lines(document.lines))
    return None if area is None else sign(document) * area


# --- the three-way comparison (PROJECT_SPEC.md §18) -------------------------


@dataclass(slots=True)
class AreaLeg:
    area_m2: Decimal | None
    source: str  # which document(s) or calculation it came from
    document_ids: list[str]


@dataclass(slots=True)
class Comparison:
    quoted: AreaLeg
    executed: AreaLeg
    invoiced: AreaLeg
    warnings: list[dict]
    quote_skipped: bool
    quote_skip_reason: str | None


def _differs(a: Decimal | None, b: Decimal | None) -> bool:
    if a is None or b is None:
        return False
    base = max(a, b)
    return base > 0 and abs(a - b) / base > DIFFERENCE_TOLERANCE


async def compare(session: AsyncSession, job: Job) -> Comparison:
    quotes = list(
        (await session.execute(select(Quote).where(Quote.job_id == job.id).order_by(Quote.created_at.desc())))
        .scalars()
        .all()
    )
    accepted = [q for q in quotes if q.status == QuoteStatus.ACCEPTED]
    sent = [q for q in quotes if q.status == QuoteStatus.SENT]
    basis = accepted[:1] or sent[:1]
    quoted = AreaLeg(None, "none", [])
    if basis:
        quote = basis[0]
        quoted = AreaLeg(area_m2(parse_lines(quote.lines)), quote.status.value, [str(quote.id)])

    coverage = await compute_job_parcel_coverage(session, job)
    executed = AreaLeg(None, coverage.status.value, [])
    if coverage.result is not None:
        executed = AreaLeg(Decimal(str(round(coverage.result.covered_m2, 3))), "parcel_coverage", [])

    invoices = list(
        (
            await session.execute(
                select(Invoice).where(
                    Invoice.job_id == job.id,
                    Invoice.status.in_((InvoiceStatus.ISSUED, InvoiceStatus.PAID)),
                )
            )
        )
        .scalars()
        .all()
    )
    invoiced = AreaLeg(None, "none", [])
    areas = [a for a in (signed_area_m2(i) for i in invoices) if a is not None]
    if areas:
        invoiced = AreaLeg(sum(areas, Decimal(0)), "issued_invoices", [str(i.id) for i in invoices])

    warnings = []
    if _differs(quoted.area_m2, executed.area_m2):
        warnings.append({"code": "quoted_vs_executed", "text": "Executed area differs from the quote"})
    if _differs(executed.area_m2, invoiced.area_m2):
        warnings.append(
            {"code": "executed_vs_invoiced", "text": "Invoiced area differs from the executed area"}
        )
    if _differs(quoted.area_m2, invoiced.area_m2):
        warnings.append({"code": "quoted_vs_invoiced", "text": "Invoiced area differs from the quote"})
    if executed.area_m2 is not None and not invoices:
        warnings.append({"code": "not_invoiced", "text": "Work was executed but no invoice has been issued"})
    if not quotes and job.quote_skipped_at is None:
        warnings.append(
            {"code": "no_quote_decision", "text": "No quote, and no recorded choice to work without one"}
        )
    return Comparison(
        quoted=quoted,
        executed=executed,
        invoiced=invoiced,
        warnings=warnings,
        quote_skipped=job.quote_skipped_at is not None,
        quote_skip_reason=job.quote_skip_reason,
    )


def default_due_date(issue: date, organization: Organization) -> date:
    return issue + timedelta(days=organization.payment_term_days)
