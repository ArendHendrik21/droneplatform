"""Quotes, invoices and the quoted / executed / invoiced comparison
(PROJECT_SPEC.md §8, §17, §18; docs/adr/0010-quotes-invoices.md).

Drafts are edited freely. Sending a quote or issuing an invoice gives it a
number, freezes sender, addressee, lines and totals (database trigger,
alembic 0017) and has the worker render the PDF. No DELETE: a draft that is
not wanted is cancelled; an issued invoice is corrected with a credit
invoice that refers to it (alembic 0019).
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.commercial import service
from app.commercial.lines import LineUnit, parse_lines, totals
from app.commercial.models import AreaBasis, DocumentKind, Invoice, InvoiceStatus, Quote, QuoteStatus
from app.commercial.pdf import euro
from app.commercial.tasks import document_render_task
from app.customers.models import Customer
from app.jobs.models import Job
from app.jobs.parcel_coverage import compute_job_parcel_coverage
from app.organizations.models import Organization
from app.properties.models import Property
from app.shared.db import get_db_session
from app.shared.storage import StorageService

router = APIRouter(tags=["commercial"])

_UNPROCESSABLE = status.HTTP_422_UNPROCESSABLE_CONTENT


# --- schemas -----------------------------------------------------------------


class LinePayload(BaseModel):
    description: str
    unit: LineUnit
    quantity: Decimal
    unit_price_cents: int
    vat_rate: Decimal = Decimal("21")


class QuoteWriteRequest(BaseModel):
    lines: list[LinePayload] = Field(default_factory=list, max_length=100)
    valid_until: date | None = None
    terms: str | None = Field(default=None, max_length=4000)
    notes: str | None = Field(default=None, max_length=4000)


class InvoiceCreateRequest(BaseModel):
    # Where the lines start from: the quote's lines, the quote's lines with
    # the executed area, or empty (PROJECT_SPEC.md §17: open which is right).
    start_from: AreaBasis = AreaBasis.QUOTED
    quote_id: uuid.UUID | None = None


class InvoiceWriteRequest(BaseModel):
    lines: list[LinePayload] = Field(default_factory=list, max_length=100)
    notes: str | None = Field(default=None, max_length=4000)


class QuoteDecisionRequest(BaseModel):
    decision: QuoteStatus


class QuoteSkipRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)


class DocumentResponse(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    kind: DocumentKind
    status: str
    number: str | None
    issue_date: date | None
    valid_until: date | None = None
    due_date: date | None = None
    terms: str | None = None
    notes: str | None
    lines: list[dict]
    parties: dict | None
    subtotal_cents: int
    vat_cents: int
    total_cents: int
    vat_by_rate: dict
    area_m2: float | None
    area_basis: str | None = None
    quote_id: uuid.UUID | None = None
    pdf_ready: bool
    decided_at: datetime | None = None
    paid_at: datetime | None = None
    created_at: datetime
    # A credit invoice: the invoice it corrects, and that invoice's number.
    credits_invoice_id: uuid.UUID | None = None
    credits_invoice_number: str | None = None
    # An invoice: how much of it issued credit invoices have corrected.
    credited_cents: int = 0


class AreaLegResponse(BaseModel):
    area_m2: float | None
    source: str
    document_ids: list[str]


class CommercialSummary(BaseModel):
    quotes: list[DocumentResponse]
    invoices: list[DocumentResponse]
    quoted: AreaLegResponse
    executed: AreaLegResponse
    invoiced: AreaLegResponse
    warnings: list[dict]
    quote_skipped: bool
    quote_skip_reason: str | None
    missing_billing_details: list[str]


# --- helpers -------------------------------------------------------------------


def _response(
    kind: DocumentKind,
    document: Quote | Invoice,
    *,
    credited_cents: int = 0,
    credits_invoice_number: str | None = None,
) -> DocumentResponse:
    lines = parse_lines(document.lines)
    area = service.signed_area_m2(document)
    factor = service.sign(document)
    vat_by_rate = {
        rate: {key: factor * value for key, value in parts.items()}
        for rate, parts in totals(lines).vat_by_rate.items()
    }
    return DocumentResponse(
        id=document.id,
        job_id=document.job_id,
        kind=kind,
        status=document.status.value,
        number=document.number,
        issue_date=document.issue_date,
        valid_until=getattr(document, "valid_until", None),
        due_date=getattr(document, "due_date", None),
        terms=getattr(document, "terms", None),
        notes=document.notes,
        lines=document.lines,
        parties=document.parties,
        subtotal_cents=document.subtotal_cents,
        vat_cents=document.vat_cents,
        total_cents=document.total_cents,
        vat_by_rate=vat_by_rate,
        area_m2=float(area) if area is not None else None,
        area_basis=getattr(document, "area_basis", None),
        quote_id=getattr(document, "quote_id", None),
        pdf_ready=document.pdf_storage_key is not None,
        decided_at=getattr(document, "decided_at", None),
        paid_at=getattr(document, "paid_at", None),
        created_at=document.created_at,
        credits_invoice_id=getattr(document, "credits_invoice_id", None),
        credits_invoice_number=credits_invoice_number,
        credited_cents=credited_cents,
    )


def _apply_lines(document: Quote | Invoice, lines: list[LinePayload]) -> None:
    try:
        service.apply_lines(document, [line.model_dump(mode="json") for line in lines])
    except ValidationError as exc:
        raise HTTPException(status_code=_UNPROCESSABLE, detail=exc.errors(include_url=False)) from exc


async def _job_or_404(session: AsyncSession, job_id: uuid.UUID) -> Job:
    job = await session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return job


async def _quote_or_404(session: AsyncSession, quote_id: uuid.UUID) -> Quote:
    quote = await session.get(Quote, quote_id)
    if quote is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quote not found")
    return quote


async def _invoice_or_404(session: AsyncSession, invoice_id: uuid.UUID) -> Invoice:
    invoice = await session.get(Invoice, invoice_id)
    if invoice is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    return invoice


_COUNTED = (InvoiceStatus.ISSUED, InvoiceStatus.PAID)


async def _credited_cents(session: AsyncSession, invoice: Invoice) -> int:
    """How much issued credit invoices have corrected of this invoice (positive)."""
    credits = (
        (
            await session.execute(
                select(Invoice.total_cents).where(
                    Invoice.credits_invoice_id == invoice.id, Invoice.status.in_(_COUNTED)
                )
            )
        )
        .scalars()
        .all()
    )
    return -sum(credits)


async def _invoice_response(session: AsyncSession, invoice: Invoice) -> DocumentResponse:
    if invoice.is_credit:
        original = await session.get(Invoice, invoice.credits_invoice_id)
        return _response(DocumentKind.INVOICE, invoice, credits_invoice_number=original.number)
    return _response(DocumentKind.INVOICE, invoice, credited_cents=await _credited_cents(session, invoice))


async def _organization(session: AsyncSession, context: RequestContext) -> Organization:
    return await session.get(Organization, context.organization_id)


def _today(organization: Organization) -> date:
    return datetime.now(ZoneInfo(organization.time_zone)).date()


async def _audit(session, context, event_type: str, kind: DocumentKind, document, **detail) -> None:
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type=event_type,
        entity_type=kind.value,
        entity_id=document.id,
        detail={"job_id": str(document.job_id), "number": document.number, **detail},
    )


async def _freeze(
    session: AsyncSession, context: RequestContext, document: Quote | Invoice, *, kind: DocumentKind
) -> Organization:
    """Number, date and parties: the moment a document leaves the operator."""
    if not document.lines:
        raise HTTPException(status_code=_UNPROCESSABLE, detail="Add at least one line first")
    organization = await _organization(session, context)
    missing = service.missing_sender_fields(organization, for_invoice=kind == DocumentKind.INVOICE)
    if missing:
        raise HTTPException(
            status_code=_UNPROCESSABLE,
            detail=f"Fill in your billing details in Settings first: {', '.join(missing)}",
        )
    job = await session.get(Job, document.job_id)
    customer = await session.get(Customer, job.customer_id) if job.customer_id else None
    if kind == DocumentKind.INVOICE and customer is None:
        raise HTTPException(status_code=_UNPROCESSABLE, detail="An invoice needs a customer on the job")
    prop = await session.get(Property, job.property_id) if job.property_id else None
    today = _today(organization)
    document.number = await service.next_number(
        session, organization_id=context.organization_id, kind=kind, year=today.year
    )
    document.issue_date = today
    document.parties = service.parties_snapshot(organization, customer, job, prop.name if prop else None)
    return organization


def _enqueue_render(kind: DocumentKind, document_id: uuid.UUID, organization_id: uuid.UUID) -> None:
    document_render_task.delay(kind.value, str(document_id), str(organization_id))


async def _pdf(document: Quote | Invoice) -> Response:
    if document.pdf_storage_key is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="PDF not ready yet")
    content = StorageService().download(key=document.pdf_storage_key)
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{document.number}.pdf"',
            "X-Content-SHA256": document.pdf_sha256 or "",
        },
    )


# --- job summary ---------------------------------------------------------------


@router.get("/jobs/{job_id}/commercial", response_model=CommercialSummary)
async def commercial_summary(
    job_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> CommercialSummary:
    job = await _job_or_404(session, job_id)
    quotes = (
        (await session.execute(select(Quote).where(Quote.job_id == job_id).order_by(Quote.created_at.desc())))
        .scalars()
        .all()
    )
    invoices = (
        (
            await session.execute(
                select(Invoice).where(Invoice.job_id == job_id).order_by(Invoice.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    comparison = await service.compare(session, job)
    organization = await _organization(session, context)

    def leg(value: service.AreaLeg) -> AreaLegResponse:
        return AreaLegResponse(
            area_m2=float(value.area_m2) if value.area_m2 is not None else None,
            source=value.source,
            document_ids=value.document_ids,
        )

    return CommercialSummary(
        quotes=[_response(DocumentKind.QUOTE, q) for q in quotes],
        invoices=[await _invoice_response(session, i) for i in invoices],
        quoted=leg(comparison.quoted),
        executed=leg(comparison.executed),
        invoiced=leg(comparison.invoiced),
        warnings=comparison.warnings,
        quote_skipped=comparison.quote_skipped,
        quote_skip_reason=comparison.quote_skip_reason,
        missing_billing_details=service.missing_sender_fields(organization, for_invoice=True),
    )


@router.put("/jobs/{job_id}/quote-skip", status_code=status.HTTP_204_NO_CONTENT)
async def skip_quote(
    job_id: uuid.UUID,
    payload: QuoteSkipRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Record that this job runs without a quote, and why (PROJECT_SPEC.md §8)."""
    job = await _job_or_404(session, job_id)
    job.quote_skipped_at = datetime.now(UTC)
    job.quote_skip_reason = payload.reason.strip()
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="job.quote_skipped",
        entity_type="job",
        entity_id=job.id,
        detail={"reason": job.quote_skip_reason},
    )


@router.delete("/jobs/{job_id}/quote-skip", status_code=status.HTTP_204_NO_CONTENT)
async def unskip_quote(
    job_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    job = await _job_or_404(session, job_id)
    if job.quote_skipped_at is not None:
        job.quote_skipped_at = None
        job.quote_skip_reason = None
        await record_audit_event(
            session,
            organization_id=context.organization_id,
            actor_user_id=context.user_id,
            event_type="job.quote_skip_withdrawn",
            entity_type="job",
            entity_id=job.id,
        )


# --- quotes ----------------------------------------------------------------------


@router.post("/jobs/{job_id}/quotes", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def create_quote(
    job_id: uuid.UUID,
    payload: QuoteWriteRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    await _job_or_404(session, job_id)
    quote = Quote(
        organization_id=context.organization_id,
        job_id=job_id,
        status=QuoteStatus.DRAFT,
        valid_until=payload.valid_until,
        terms=payload.terms,
        notes=payload.notes,
        created_by_user_id=context.user_id,
    )
    _apply_lines(quote, payload.lines)
    session.add(quote)
    await session.flush()
    await session.refresh(quote)
    await _audit(session, context, "quote.created", DocumentKind.QUOTE, quote)
    return _response(DocumentKind.QUOTE, quote)


@router.put("/quotes/{quote_id}", response_model=DocumentResponse)
async def update_quote(
    quote_id: uuid.UUID,
    payload: QuoteWriteRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    quote = await _quote_or_404(session, quote_id)
    if quote.status != QuoteStatus.DRAFT:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A sent quote cannot be changed")
    _apply_lines(quote, payload.lines)
    quote.valid_until = payload.valid_until
    quote.terms = payload.terms
    quote.notes = payload.notes
    await session.flush()
    await session.refresh(quote)
    await _audit(session, context, "quote.updated", DocumentKind.QUOTE, quote)
    return _response(DocumentKind.QUOTE, quote)


@router.post("/quotes/{quote_id}/send", response_model=DocumentResponse)
async def send_quote(
    quote_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    """Mark the quote as sent: numbered, frozen, PDF rendered. Sending it to
    the customer is the operator's own step (e-mail, share)."""
    quote = await _quote_or_404(session, quote_id)
    if quote.status != QuoteStatus.DRAFT:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only a draft quote can be sent")
    await _freeze(session, context, quote, kind=DocumentKind.QUOTE)
    quote.status = QuoteStatus.SENT
    await session.flush()
    await session.refresh(quote)
    await _audit(session, context, "quote.sent", DocumentKind.QUOTE, quote, total_cents=quote.total_cents)
    background_tasks.add_task(_enqueue_render, DocumentKind.QUOTE, quote.id, context.organization_id)
    return _response(DocumentKind.QUOTE, quote)


@router.post("/quotes/{quote_id}/decision", response_model=DocumentResponse)
async def decide_quote(
    quote_id: uuid.UUID,
    payload: QuoteDecisionRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    """Record the customer's answer, or cancel the quote."""
    quote = await _quote_or_404(session, quote_id)
    allowed = {
        QuoteStatus.DRAFT: {QuoteStatus.CANCELLED},
        QuoteStatus.SENT: {QuoteStatus.ACCEPTED, QuoteStatus.DECLINED, QuoteStatus.CANCELLED},
    }
    if payload.decision not in allowed.get(quote.status, set()):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A {quote.status.value} quote cannot become {payload.decision.value}",
        )
    quote.status = payload.decision
    quote.decided_at = datetime.now(UTC)
    await session.flush()
    await session.refresh(quote)
    await _audit(session, context, f"quote.{payload.decision.value}", DocumentKind.QUOTE, quote)
    return _response(DocumentKind.QUOTE, quote)


@router.get("/quotes/{quote_id}/pdf")
async def quote_pdf(
    quote_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    return await _pdf(await _quote_or_404(session, quote_id))


# --- invoices --------------------------------------------------------------------


@router.post("/jobs/{job_id}/invoices", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def create_invoice(
    job_id: uuid.UUID,
    payload: InvoiceCreateRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    """A draft invoice, starting from the quote, from the quote with the
    executed area, or empty. The choice is stored as `area_basis`."""
    job = await _job_or_404(session, job_id)
    quote = None
    if payload.quote_id is not None:
        quote = await _quote_or_404(session, payload.quote_id)
        if quote.job_id != job.id:
            raise HTTPException(status_code=_UNPROCESSABLE, detail="The quote belongs to another job")
    elif payload.start_from != AreaBasis.MANUAL:
        quote = (
            (
                await session.execute(
                    select(Quote)
                    .where(Quote.job_id == job.id, Quote.status.in_((QuoteStatus.ACCEPTED, QuoteStatus.SENT)))
                    .order_by(Quote.status.desc(), Quote.created_at.desc())
                )
            )
            .scalars()
            .first()
        )

    raw_lines: list[dict] = [dict(line) for line in quote.lines] if quote is not None else []
    if payload.start_from == AreaBasis.MANUAL:
        raw_lines = []
    elif payload.start_from == AreaBasis.EXECUTED:
        coverage = await compute_job_parcel_coverage(session, job)
        if coverage.result is None:
            raise HTTPException(
                status_code=_UNPROCESSABLE,
                detail="No executed area yet: the job needs a parcel boundary and application flights",
            )
        executed = str(Decimal(str(round(coverage.result.covered_m2, 3))))
        area_lines = [line for line in raw_lines if line["unit"] == LineUnit.AREA.value]
        if len(area_lines) == 1:
            area_lines[0]["quantity"] = executed
        elif not area_lines:
            raw_lines.insert(
                0,
                {
                    "description": "Behandeling perceel (uitgevoerde oppervlakte)",
                    "unit": LineUnit.AREA.value,
                    "quantity": executed,
                    "unit_price_cents": 0,
                    "vat_rate": "21",
                },
            )
        else:
            raise HTTPException(
                status_code=_UNPROCESSABLE,
                detail="The quote has several area lines; start from the quote and adjust the areas yourself",
            )
    elif payload.start_from == AreaBasis.QUOTED and quote is None:
        raise HTTPException(
            status_code=_UNPROCESSABLE, detail="There is no sent or accepted quote to start from"
        )

    invoice = Invoice(
        organization_id=context.organization_id,
        job_id=job.id,
        status=InvoiceStatus.DRAFT,
        quote_id=quote.id if quote is not None and payload.start_from != AreaBasis.MANUAL else None,
        area_basis=payload.start_from.value,
        created_by_user_id=context.user_id,
    )
    _apply_lines(invoice, [LinePayload.model_validate(line) for line in raw_lines])
    session.add(invoice)
    await session.flush()
    await session.refresh(invoice)
    await _audit(
        session, context, "invoice.created", DocumentKind.INVOICE, invoice, area_basis=invoice.area_basis
    )
    return _response(DocumentKind.INVOICE, invoice)


@router.put("/invoices/{invoice_id}", response_model=DocumentResponse)
async def update_invoice(
    invoice_id: uuid.UUID,
    payload: InvoiceWriteRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    invoice = await _invoice_or_404(session, invoice_id)
    if invoice.status != InvoiceStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="An issued invoice cannot be changed"
        )
    before = service.area_m2(parse_lines(invoice.lines))
    _apply_lines(invoice, payload.lines)
    after = service.area_m2(parse_lines(invoice.lines))
    # The operator typed another area (more than rounding of the shown ha).
    typed = (before is None) != (after is None) or (
        before is not None and after is not None and abs(after - before) > Decimal(1)
    )
    if typed and not invoice.is_credit:
        invoice.area_basis = AreaBasis.MANUAL.value
    invoice.notes = payload.notes
    await session.flush()
    await session.refresh(invoice)
    await _audit(session, context, "invoice.updated", DocumentKind.INVOICE, invoice)
    return await _invoice_response(session, invoice)


@router.post("/invoices/{invoice_id}/issue", response_model=DocumentResponse)
async def issue_invoice(
    invoice_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    invoice = await _invoice_or_404(session, invoice_id)
    if invoice.status != InvoiceStatus.DRAFT:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only a draft invoice can be issued")
    if invoice.is_credit:
        original = await session.get(Invoice, invoice.credits_invoice_id, with_for_update=True)
        remaining = original.total_cents - await _credited_cents(session, original)
        if -invoice.total_cents > remaining:
            raise HTTPException(
                status_code=_UNPROCESSABLE,
                detail=f"The credit is more than what is left to credit on {original.number} "
                f"({euro(remaining)})",
            )
        if invoice.total_cents == 0:
            raise HTTPException(status_code=_UNPROCESSABLE, detail="A credit invoice of 0 credits nothing")
    organization = await _freeze(session, context, invoice, kind=DocumentKind.INVOICE)
    invoice.due_date = service.default_due_date(invoice.issue_date, organization)
    invoice.status = InvoiceStatus.ISSUED
    await session.flush()
    await session.refresh(invoice)
    await _audit(
        session, context, "invoice.issued", DocumentKind.INVOICE, invoice, total_cents=invoice.total_cents
    )
    background_tasks.add_task(_enqueue_render, DocumentKind.INVOICE, invoice.id, context.organization_id)
    return await _invoice_response(session, invoice)


@router.post("/invoices/{invoice_id}/paid", response_model=DocumentResponse)
async def mark_invoice_paid(
    invoice_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    invoice = await _invoice_or_404(session, invoice_id)
    if invoice.status != InvoiceStatus.ISSUED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only an issued invoice can be paid")
    invoice.status = InvoiceStatus.PAID
    invoice.paid_at = datetime.now(UTC)
    await session.flush()
    await session.refresh(invoice)
    await _audit(session, context, "invoice.paid", DocumentKind.INVOICE, invoice)
    return await _invoice_response(session, invoice)


@router.post(
    "/invoices/{invoice_id}/credit", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED
)
async def credit_invoice(
    invoice_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    """A draft credit invoice for an issued invoice, with its lines (a full
    credit); remove or lower lines for a partial one before issuing."""
    original = await _invoice_or_404(session, invoice_id)
    if original.is_credit or original.status not in _COUNTED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Only an issued invoice can be credited"
        )
    existing = (
        await session.execute(
            select(Invoice.id).where(
                Invoice.credits_invoice_id == original.id, Invoice.status == InvoiceStatus.DRAFT
            )
        )
    ).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="There is already a draft credit for this invoice"
        )
    if original.total_cents - await _credited_cents(session, original) <= 0:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This invoice is fully credited")
    credit = Invoice(
        organization_id=context.organization_id,
        job_id=original.job_id,
        status=InvoiceStatus.DRAFT,
        credits_invoice_id=original.id,
        created_by_user_id=context.user_id,
        notes=f"Creditering van factuur {original.number} van {original.issue_date:%d-%m-%Y}",
    )
    _apply_lines(credit, [LinePayload.model_validate(line) for line in original.lines])
    session.add(credit)
    await session.flush()
    await session.refresh(credit)
    await _audit(
        session, context, "invoice.credit_created", DocumentKind.INVOICE, credit, credits=original.number
    )
    return await _invoice_response(session, credit)


@router.post("/invoices/{invoice_id}/cancel", response_model=DocumentResponse)
async def cancel_invoice(
    invoice_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    invoice = await _invoice_or_404(session, invoice_id)
    if invoice.status != InvoiceStatus.DRAFT:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An issued invoice is corrected with a credit invoice, not cancelled",
        )
    invoice.status = InvoiceStatus.CANCELLED
    await session.flush()
    await session.refresh(invoice)
    await _audit(session, context, "invoice.cancelled", DocumentKind.INVOICE, invoice)
    return await _invoice_response(session, invoice)


@router.get("/invoices/{invoice_id}/pdf")
async def invoice_pdf(
    invoice_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    return await _pdf(await _invoice_or_404(session, invoice_id))
