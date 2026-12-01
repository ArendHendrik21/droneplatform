"""Documents (PROJECT_SPEC.md §16; SECURITY.md §13; docs/adr/0012-documents.md).

Upload to the organization, a customer or a job. The file is kept unchanged
with its checksum; descriptive fields (title, kind, reference, issuer,
validity, notes) can be corrected and every change is an audit event. A new
version is a new row; the old one stays, marked superseded. Nothing is
deleted: a document is withdrawn with a reason.
"""

import io
import uuid
from datetime import UTC, date, datetime
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.config.settings import get_settings
from app.customers.models import Customer
from app.documents import calendar, service
from app.documents.models import VALIDITY_KINDS, Document, DocumentKind
from app.jobs.models import Job
from app.organizations.models import Organization
from app.shared.db import get_db_session
from app.shared.storage import StorageService

router = APIRouter(tags=["documents"])

_UNPROCESSABLE = 422


class DocumentResponse(BaseModel):
    id: uuid.UUID
    scope: str  # organization | customer | job
    customer_id: uuid.UUID | None
    job_id: uuid.UUID | None
    kind: DocumentKind
    title: str
    reference: str | None
    issued_by: str | None
    valid_from: date | None
    valid_until: date | None
    notes: str | None
    original_filename: str
    mime_type: str
    size_bytes: int
    sha256_checksum: str
    uploaded_by_user_id: uuid.UUID | None
    created_at: datetime
    supersedes_id: uuid.UUID | None
    superseded_by_id: uuid.UUID | None
    withdrawn_at: datetime | None
    withdrawn_reason: str | None
    is_current: bool


class DocumentUpdate(BaseModel):
    kind: DocumentKind | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    reference: str | None = Field(default=None, max_length=120)
    issued_by: str | None = Field(default=None, max_length=200)
    valid_from: date | None = None
    valid_until: date | None = None
    notes: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def _order(self) -> "DocumentUpdate":
        if self.valid_from and self.valid_until and self.valid_from > self.valid_until:
            raise ValueError("valid_from is after valid_until")
        return self


class WithdrawRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)


def _response(document: Document) -> DocumentResponse:
    scope = "job" if document.job_id else ("customer" if document.customer_id else "organization")
    return DocumentResponse(
        id=document.id,
        scope=scope,
        customer_id=document.customer_id,
        job_id=document.job_id,
        kind=document.kind,
        title=document.title,
        reference=document.reference,
        issued_by=document.issued_by,
        valid_from=document.valid_from,
        valid_until=document.valid_until,
        notes=document.notes,
        original_filename=document.original_filename,
        mime_type=document.mime_type,
        size_bytes=document.size_bytes,
        sha256_checksum=document.sha256_checksum,
        uploaded_by_user_id=document.uploaded_by_user_id,
        created_at=document.created_at,
        supersedes_id=document.supersedes_id,
        superseded_by_id=document.superseded_by_id,
        withdrawn_at=document.withdrawn_at,
        withdrawn_reason=document.withdrawn_reason,
        is_current=document.is_current,
    )


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def _parse_date(value: str | None, field: str) -> date | None:
    value = _clean(value)
    if value is None:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=_UNPROCESSABLE, detail=f"{field} is not a date (YYYY-MM-DD)") from exc


async def _document_or_404(session: AsyncSession, document_id: uuid.UUID, *, lock: bool = False) -> Document:
    query = select(Document).where(Document.id == document_id)
    if lock:
        query = query.with_for_update()
    document = (await session.execute(query)).scalar_one_or_none()
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return document


async def _store(file: UploadFile, context: RequestContext) -> tuple[bytes, str, str, str]:
    """(content, safe filename, mime type, storage key) after validation and upload."""
    content = await file.read()
    filename = service.safe_filename(file.filename or "document")
    try:
        mime_type = service.validate(filename=filename, content=content)
    except service.DocumentUploadError as exc:
        raise HTTPException(status_code=_UNPROCESSABLE, detail=str(exc)) from exc
    storage = StorageService()
    key = storage.generate_storage_key(
        organization_id=context.organization_id, category="documents", filename=filename
    )
    storage.upload(key=key, fileobj=io.BytesIO(content), content_type=mime_type)
    return content, filename, mime_type, key


async def _audit(
    session: AsyncSession, context: RequestContext, event: str, document: Document, **detail: object
) -> None:
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type=event,
        entity_type="document",
        entity_id=document.id,
        detail={"title": document.title, "kind": document.kind.value, **detail},
    )


@router.post("/documents", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    kind: DocumentKind = Form(...),
    title: str = Form(..., min_length=1, max_length=200),
    customer_id: uuid.UUID | None = Form(default=None),
    job_id: uuid.UUID | None = Form(default=None),
    reference: str | None = Form(default=None, max_length=120),
    issued_by: str | None = Form(default=None, max_length=200),
    valid_from: str | None = Form(default=None),
    valid_until: str | None = Form(default=None),
    notes: str | None = Form(default=None, max_length=4000),
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    if job_id is not None:
        job = await session.get(Job, job_id)
        if job is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
        if customer_id is not None and customer_id != job.customer_id:
            raise HTTPException(status_code=_UNPROCESSABLE, detail="The job belongs to another customer")
        customer_id = job.customer_id
    elif customer_id is not None and await session.get(Customer, customer_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
    start, end = _parse_date(valid_from, "valid_from"), _parse_date(valid_until, "valid_until")
    if start and end and start > end:
        raise HTTPException(status_code=_UNPROCESSABLE, detail="valid_from is after valid_until")

    content, filename, mime_type, key = await _store(file, context)
    document = Document(
        organization_id=context.organization_id,
        customer_id=customer_id,
        job_id=job_id,
        kind=kind,
        title=title.strip(),
        reference=_clean(reference),
        issued_by=_clean(issued_by),
        valid_from=start,
        valid_until=end,
        notes=_clean(notes),
        original_filename=filename,
        mime_type=mime_type,
        size_bytes=len(content),
        sha256_checksum=service.sha256(content),
        storage_key=key,
        uploaded_by_user_id=context.user_id,
    )
    session.add(document)
    await session.flush()
    await session.refresh(document)
    await _audit(session, context, "document.uploaded", document, sha256=document.sha256_checksum)
    return _response(document)


@router.get("/documents", response_model=list[DocumentResponse])
async def list_documents(
    scope: str | None = Query(default=None, pattern="^(organization|customer|job)$"),
    customer_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    include_history: bool = False,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[DocumentResponse]:
    """Current documents (not superseded, not withdrawn) unless include_history.

    job_id: the job's documents. customer_id: documents of that customer,
    including those on its jobs. scope=organization: organization documents.
    """
    query = select(Document)
    if job_id is not None:
        query = query.where(Document.job_id == job_id)
    elif customer_id is not None:
        query = query.where(Document.customer_id == customer_id)
    elif scope == "organization":
        query = query.where(Document.customer_id.is_(None), Document.job_id.is_(None))
    if not include_history:
        query = query.where(Document.superseded_by_id.is_(None), Document.withdrawn_at.is_(None))
    rows = (await session.execute(query.order_by(Document.created_at.desc()))).scalars().all()
    return [_response(d) for d in rows]


@router.get("/documents/calendar.ics")
async def document_expiry_calendar(
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    """Last valid days of the organization's current permits, registrations,
    certificates and insurance as an iCalendar file with reminders 30 and 7
    days before (docs/adr/0017-expiry-calendar.md). Documents without a
    recorded end date are not in it; nothing is guessed."""
    rows = (
        (
            await session.execute(
                select(Document).where(
                    Document.customer_id.is_(None),
                    Document.job_id.is_(None),
                    Document.kind.in_(VALIDITY_KINDS),
                )
            )
        )
        .scalars()
        .all()
    )
    by_id = {d.id: d for d in rows}
    entries = []
    for document in sorted(rows, key=lambda d: (d.valid_until or date.max, d.title)):
        if not document.is_current or document.valid_until is None:
            continue
        first, sequence = document, 0
        while first.supersedes_id is not None and first.supersedes_id in by_id:
            first, sequence = by_id[first.supersedes_id], sequence + 1
        entries.append(
            calendar.ExpiryEntry(
                uid_id=str(first.id),
                sequence=sequence,
                kind=document.kind.value,
                title=document.title,
                issued_by=document.issued_by,
                reference=document.reference,
                valid_until=document.valid_until,
            )
        )
    organization = await session.get(Organization, context.organization_id)
    body = calendar.render(
        entries,
        organization_name=organization.name if organization else "",
        stamp=datetime.now(UTC),
        domain=urlparse(get_settings().public_app_url).hostname or "droneplatform",
    )
    return Response(
        content=body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="document-expiry.ics"'},
    )


@router.get("/documents/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    return _response(await _document_or_404(session, document_id))


@router.get("/documents/{document_id}/versions", response_model=list[DocumentResponse])
async def document_versions(
    document_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> list[DocumentResponse]:
    """All versions, newest first."""
    document = await _document_or_404(session, document_id)
    while document.superseded_by_id is not None:
        document = await _document_or_404(session, document.superseded_by_id)
    versions = [document]
    while versions[-1].supersedes_id is not None:
        versions.append(await _document_or_404(session, versions[-1].supersedes_id))
    return [_response(d) for d in versions]


@router.get("/documents/{document_id}/file")
async def download_document(
    document_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> Response:
    document = await _document_or_404(session, document_id)
    content = StorageService().download(key=document.storage_key)
    if service.sha256(content) != document.sha256_checksum:
        # The stored file is not what was uploaded; never serve it as if it were.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The stored file does not match its checksum",
        )
    return Response(
        content=content,
        media_type=document.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{document.original_filename}"',
            "X-Content-SHA256": document.sha256_checksum,
        },
    )


@router.patch("/documents/{document_id}", response_model=DocumentResponse)
async def update_document(
    document_id: uuid.UUID,
    payload: DocumentUpdate,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    document = await _document_or_404(session, document_id, lock=True)
    if not document.is_current:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Only the current version can be changed"
        )
    changes = payload.model_dump(exclude_unset=True)
    for field in ("reference", "issued_by", "notes"):
        if field in changes:
            changes[field] = _clean(changes[field])
    if "title" in changes and changes["title"] is None:
        raise HTTPException(status_code=_UNPROCESSABLE, detail="A document needs a title")
    start = changes.get("valid_from", document.valid_from)
    end = changes.get("valid_until", document.valid_until)
    if start and end and start > end:
        raise HTTPException(status_code=_UNPROCESSABLE, detail="valid_from is after valid_until")
    before = {field: getattr(document, field) for field in changes}
    for field, value in changes.items():
        setattr(document, field, value)
    await session.flush()
    await session.refresh(document)
    changed = {
        field: {
            "from": str(before[field]) if before[field] is not None else None,
            "to": str(value) if value else None,
        }
        for field, value in changes.items()
        if before[field] != value
    }
    if changed:
        await _audit(session, context, "document.details_changed", document, changes=changed)
    return _response(document)


@router.post(
    "/documents/{document_id}/versions", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED
)
async def upload_version(
    document_id: uuid.UUID,
    file: UploadFile = File(...),
    title: str | None = Form(default=None, max_length=200),
    reference: str | None = Form(default=None, max_length=120),
    issued_by: str | None = Form(default=None, max_length=200),
    valid_from: str | None = Form(default=None),
    valid_until: str | None = Form(default=None),
    notes: str | None = Form(default=None, max_length=4000),
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    """A new version keeps the scope and kind; descriptive fields not sent are
    carried over from the version it supersedes (a renewed permit usually
    needs a new valid_until)."""
    previous = await _document_or_404(session, document_id, lock=True)
    if not previous.is_current:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Only the current version can get a new version"
        )
    start = _parse_date(valid_from, "valid_from") if valid_from is not None else previous.valid_from
    end = _parse_date(valid_until, "valid_until") if valid_until is not None else previous.valid_until
    if start and end and start > end:
        raise HTTPException(status_code=_UNPROCESSABLE, detail="valid_from is after valid_until")
    content, filename, mime_type, key = await _store(file, context)
    document = Document(
        organization_id=context.organization_id,
        customer_id=previous.customer_id,
        job_id=previous.job_id,
        kind=previous.kind,
        title=_clean(title) or previous.title,
        reference=_clean(reference) if reference is not None else previous.reference,
        issued_by=_clean(issued_by) if issued_by is not None else previous.issued_by,
        valid_from=start,
        valid_until=end,
        notes=_clean(notes) if notes is not None else previous.notes,
        original_filename=filename,
        mime_type=mime_type,
        size_bytes=len(content),
        sha256_checksum=service.sha256(content),
        storage_key=key,
        uploaded_by_user_id=context.user_id,
        supersedes_id=previous.id,
    )
    session.add(document)
    await session.flush()
    previous.superseded_by_id = document.id
    await session.flush()
    await session.refresh(document)
    await _audit(
        session,
        context,
        "document.version_uploaded",
        document,
        supersedes=str(previous.id),
        sha256=document.sha256_checksum,
    )
    return _response(document)


@router.post("/documents/{document_id}/withdraw", response_model=DocumentResponse)
async def withdraw_document(
    document_id: uuid.UUID,
    payload: WithdrawRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> DocumentResponse:
    document = await _document_or_404(session, document_id, lock=True)
    if not document.is_current:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Only the current version can be withdrawn"
        )
    document.withdrawn_at = datetime.now(UTC)
    document.withdrawn_by_user_id = context.user_id
    document.withdrawn_reason = payload.reason.strip()
    await session.flush()
    await session.refresh(document)
    await _audit(session, context, "document.withdrawn", document, reason=document.withdrawn_reason)
    return _response(document)
