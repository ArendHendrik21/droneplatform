"""What needs attention across the organization (docs/adr/0015-attention.md).

- organization permits, registrations, certificates and insurance that have
  expired or expire within 30 days (ADR 0012);
- issued invoices past their due date (ADR 0010);
- per open job, the number of open completion points (ADR 0011).

Everything is computed from the dossier at request time; nothing is stored.
The platform signals; the operator decides what to do (SECURITY.md §21).
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.commercial.models import Invoice, InvoiceStatus
from app.documents.models import VALIDITY_KINDS, Document
from app.jobs import completion
from app.jobs.models import Job, JobStatus
from app.organizations.models import Organization
from app.shared.db import get_db_session

router = APIRouter(tags=["attention"])

EXPIRY_WARNING = timedelta(days=30)
# Completion is evaluated per job; beyond this many open jobs the list says
# so instead of slowing every page load (docs/adr/0015).
MAX_JOBS_EVALUATED = 100


class AttentionDocument(BaseModel):
    id: uuid.UUID
    title: str
    kind: str
    valid_until: date
    expired: bool


class AttentionInvoice(BaseModel):
    id: uuid.UUID
    number: str | None
    job_id: uuid.UUID
    job_reference: str
    total_cents: int
    due_date: date
    days_overdue: int


class AttentionJob(BaseModel):
    job_id: uuid.UUID
    open_count: int
    open_labels: list[str]


class AttentionResponse(BaseModel):
    today: date
    documents: list[AttentionDocument]
    overdue_invoices: list[AttentionInvoice]
    jobs: list[AttentionJob]
    jobs_not_evaluated: int


@router.get("/attention", response_model=AttentionResponse)
async def attention(
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> AttentionResponse:
    organization = await session.get(Organization, context.organization_id)
    zone = ZoneInfo(organization.time_zone) if organization and organization.time_zone else UTC
    today = datetime.now(zone).date()

    documents = (
        (
            await session.execute(
                select(Document)
                .where(
                    Document.customer_id.is_(None),
                    Document.job_id.is_(None),
                    Document.kind.in_(VALIDITY_KINDS),
                    Document.superseded_by_id.is_(None),
                    Document.withdrawn_at.is_(None),
                    Document.valid_until.is_not(None),
                    Document.valid_until <= today + EXPIRY_WARNING,
                )
                .order_by(Document.valid_until)
            )
        )
        .scalars()
        .all()
    )

    overdue = (
        await session.execute(
            select(Invoice, Job.reference)
            .join(Job, Job.id == Invoice.job_id)
            .where(
                Invoice.status == InvoiceStatus.ISSUED,
                Invoice.credits_invoice_id.is_(None),
                Invoice.due_date.is_not(None),
                Invoice.due_date < today,
            )
            .order_by(Invoice.due_date)
        )
    ).all()

    open_jobs = (
        (
            await session.execute(
                select(Job).where(Job.status == JobStatus.OPEN).order_by(Job.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    jobs = []
    for job in open_jobs[:MAX_JOBS_EVALUATED]:
        checks = await completion.evaluate(session, job)
        open_checks = [c for c in checks if c.state == completion.CheckState.OPEN]
        jobs.append(
            AttentionJob(
                job_id=job.id, open_count=len(open_checks), open_labels=[c.label for c in open_checks]
            )
        )

    return AttentionResponse(
        today=today,
        documents=[
            AttentionDocument(
                id=d.id,
                title=d.title,
                kind=d.kind.value,
                valid_until=d.valid_until,
                expired=d.valid_until < today,
            )
            for d in documents
        ],
        overdue_invoices=[
            AttentionInvoice(
                id=invoice.id,
                number=invoice.number,
                job_id=invoice.job_id,
                job_reference=reference,
                total_cents=invoice.total_cents,
                due_date=invoice.due_date,
                days_overdue=(today - invoice.due_date).days,
            )
            for invoice, reference in overdue
        ],
        jobs=jobs,
        jobs_not_evaluated=max(0, len(open_jobs) - MAX_JOBS_EVALUATED),
    )
