"""Render a sent quote or issued invoice to PDF in the worker
(ARCHITECTURE.md §17: PDF generation never runs in the request)."""

import asyncio
import hashlib
import io
import uuid

import structlog

from app.commercial.models import DocumentKind, Invoice, Quote
from app.commercial.pdf import render_document_pdf
from app.shared.db import engine as shared_engine
from app.shared.db import tenant_session
from app.shared.storage import StorageService
from app.worker import celery_app

logger = structlog.get_logger(__name__)


def document_payload(kind: DocumentKind, document: Quote | Invoice, credited: Invoice | None = None) -> dict:
    """`credited`: for a credit invoice, the invoice it corrects."""
    return {
        "kind": kind.value,
        "number": document.number,
        "issue_date": document.issue_date.isoformat() if document.issue_date else None,
        "valid_until": getattr(document, "valid_until", None) and document.valid_until.isoformat(),
        "due_date": getattr(document, "due_date", None) and document.due_date.isoformat(),
        "parties": document.parties,
        "lines": document.lines,
        "notes": document.notes,
        "terms": getattr(document, "terms", None),
        "credits_number": credited.number if credited is not None else None,
        "credits_issue_date": credited.issue_date.isoformat() if credited is not None else None,
    }


async def _run_document_render(
    kind: DocumentKind, document_id: uuid.UUID, organization_id: uuid.UUID
) -> None:
    model = Quote if kind == DocumentKind.QUOTE else Invoice
    async with tenant_session(organization_id) as session:
        document = await session.get(model, document_id)
        if document is None or document.number is None:
            raise ValueError(f"{kind.value} {document_id} not found or not numbered")
        if document.pdf_storage_key is not None:
            return
        credited = None
        if isinstance(document, Invoice) and document.is_credit:
            credited = await session.get(Invoice, document.credits_invoice_id)
        payload = document_payload(kind, document, credited)
    pdf = render_document_pdf(payload)
    storage = StorageService()
    key = storage.generate_storage_key(
        organization_id=organization_id, category=f"{kind.value}s", filename=f"{payload['number']}.pdf"
    )
    storage.upload(key=key, fileobj=io.BytesIO(pdf), content_type="application/pdf")
    async with tenant_session(organization_id) as session:
        document = await session.get(model, document_id)
        document.pdf_storage_key = key
        document.pdf_sha256 = hashlib.sha256(pdf).hexdigest()
    logger.info("commercial_document_rendered", kind=kind.value, document_id=str(document_id))


async def _run_and_release_pool(
    kind: DocumentKind, document_id: uuid.UUID, organization_id: uuid.UUID
) -> None:
    try:
        await _run_document_render(kind, document_id, organization_id)
    finally:
        await shared_engine.dispose()


@celery_app.task(name="commercial.render", bind=True, max_retries=2, default_retry_delay=30)
def document_render_task(self, kind: str, document_id: str, organization_id: str) -> None:
    try:
        asyncio.run(
            _run_and_release_pool(DocumentKind(kind), uuid.UUID(document_id), uuid.UUID(organization_id))
        )
    except Exception as exc:  # noqa: BLE001 - retried, then left without a PDF (visible in the UI)
        raise self.retry(exc=exc) from exc
