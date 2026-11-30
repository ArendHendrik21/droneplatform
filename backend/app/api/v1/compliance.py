"""Compliance checklist per job (PROJECT_SPEC.md §6, §7; docs/adr/0013).

GET returns the rules that apply to the job (from the register in
app/compliance/rules.py), each with the operator's latest statement. POST
records a new statement: verified (with a document and/or a note), not
applicable (with a reason) or reopened. Statements are append-only and
audited. The platform never marks a rule verified itself and never states
that an operation is allowed.
"""

import uuid
from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.compliance import rules as register
from app.compliance import service
from app.compliance.models import ComplianceOutcome, ComplianceVerification
from app.documents.models import Document
from app.jobs.models import Job
from app.shared.db import get_db_session

router = APIRouter(tags=["compliance"])

_UNPROCESSABLE = 422


class EvidenceDocument(BaseModel):
    id: uuid.UUID
    title: str
    kind: str
    valid_until: date | None
    is_current: bool


class Statement(BaseModel):
    outcome: ComplianceOutcome
    note: str | None
    document: EvidenceDocument | None
    created_at: datetime
    verified_by_user_id: uuid.UUID | None
    rule_changed_since: bool


class ChecklistItem(BaseModel):
    rule_id: str
    jurisdiction: str
    track: str
    title: str
    requires: str
    source: str
    source_url: str
    rule_status: str
    last_checked: date
    certainty: str
    note: str | None
    evidence_kinds: list[str]
    state: service.ItemState
    statement: Statement | None
    # Current documents of a fitting kind (organization, this job, its customer).
    candidate_documents: list[EvidenceDocument]


class ChecklistResponse(BaseModel):
    job_id: uuid.UUID
    location_code: str | None
    location_label: str | None
    work_type: register.WorkType | None
    registration_country: str | None
    missing: list[str]
    country_covered: bool
    open_count: int
    items: list[ChecklistItem]
    locations: dict[str, str]
    work_types: list[str]


class StatementRequest(BaseModel):
    outcome: ComplianceOutcome
    document_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=2000)


def _evidence(document: Document) -> EvidenceDocument:
    return EvidenceDocument(
        id=document.id,
        title=document.title,
        kind=document.kind.value,
        valid_until=document.valid_until,
        is_current=document.is_current,
    )


async def _job_or_404(session: AsyncSession, job_id: uuid.UUID) -> Job:
    job = (await session.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return job


def _visible_documents_query(job: Job):
    """Documents that may serve as evidence for this job."""
    scopes = [
        (Document.customer_id.is_(None)) & (Document.job_id.is_(None)),
        Document.job_id == job.id,
    ]
    if job.customer_id is not None:
        scopes.append((Document.customer_id == job.customer_id) & Document.job_id.is_(None))
    return select(Document).where(or_(*scopes))


async def _response(session: AsyncSession, job: Job) -> ChecklistResponse:
    checklist = await service.build(session, job)
    documents = (
        (
            await session.execute(
                _visible_documents_query(job).where(
                    Document.superseded_by_id.is_(None), Document.withdrawn_at.is_(None)
                )
            )
        )
        .scalars()
        .all()
    )
    statement_documents: dict[uuid.UUID, Document] = {}
    ids = [i.latest.document_id for i in checklist.items if i.latest and i.latest.document_id]
    if ids:
        rows = (await session.execute(select(Document).where(Document.id.in_(ids)))).scalars().all()
        statement_documents = {d.id: d for d in rows}

    items = []
    for item in checklist.items:
        rule = item.rule
        statement = None
        if item.latest is not None:
            document = statement_documents.get(item.latest.document_id) if item.latest.document_id else None
            statement = Statement(
                outcome=item.latest.outcome,
                note=item.latest.note,
                document=_evidence(document) if document else None,
                created_at=item.latest.created_at,
                verified_by_user_id=item.latest.verified_by_user_id,
                rule_changed_since=item.latest.rule_hash != rule.content_hash,
            )
        items.append(
            ChecklistItem(
                rule_id=rule.id,
                jurisdiction=rule.jurisdiction,
                track=rule.track.value,
                title=rule.title,
                requires=rule.requires,
                source=rule.source,
                source_url=rule.source_url,
                rule_status=rule.status.value,
                last_checked=rule.last_checked,
                certainty=rule.certainty,
                note=rule.note,
                evidence_kinds=list(rule.evidence_kinds),
                state=item.state,
                statement=statement,
                candidate_documents=[_evidence(d) for d in documents if d.kind.value in rule.evidence_kinds],
            )
        )
    open_count = checklist.open_count + (
        1 if checklist.location_code and checklist.work_type and not checklist.country_covered else 0
    )
    return ChecklistResponse(
        job_id=job.id,
        location_code=checklist.location_code,
        location_label=register.LOCATIONS.get(checklist.location_code or "", checklist.location_code),
        work_type=checklist.work_type,
        registration_country=checklist.registration_country,
        missing=checklist.missing,
        country_covered=checklist.country_covered,
        open_count=open_count,
        items=items,
        locations=register.LOCATIONS,
        work_types=[w.value for w in register.WorkType],
    )


@router.get("/jobs/{job_id}/compliance", response_model=ChecklistResponse)
async def get_checklist(
    job_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> ChecklistResponse:
    return await _response(session, await _job_or_404(session, job_id))


@router.post("/jobs/{job_id}/compliance/{rule_id}", response_model=ChecklistResponse)
async def record_statement(
    job_id: uuid.UUID,
    rule_id: str,
    payload: StatementRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> ChecklistResponse:
    job = await _job_or_404(session, job_id)
    checklist = await service.build(session, job)
    rule = next((i.rule for i in checklist.items if i.rule.id == rule_id), None)
    if rule is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="This rule does not apply to this job"
        )
    note = payload.note.strip() if payload.note and payload.note.strip() else None
    document = None
    if payload.document_id is not None:
        document = (
            await session.execute(_visible_documents_query(job).where(Document.id == payload.document_id))
        ).scalar_one_or_none()
        if document is None:
            raise HTTPException(
                status_code=_UNPROCESSABLE, detail="That document is not available for this job"
            )
        if not document.is_current:
            raise HTTPException(
                status_code=_UNPROCESSABLE,
                detail="That document was replaced or withdrawn; use the current one",
            )
    if payload.outcome == ComplianceOutcome.VERIFIED and note is None and document is None:
        raise HTTPException(status_code=_UNPROCESSABLE, detail="Add a document or a note as evidence")
    if payload.outcome == ComplianceOutcome.NOT_APPLICABLE and note is None:
        raise HTTPException(status_code=_UNPROCESSABLE, detail="Say why this does not apply")
    if payload.outcome == ComplianceOutcome.REOPENED:
        document = None
    row = ComplianceVerification(
        organization_id=context.organization_id,
        job_id=job.id,
        rule_id=rule.id,
        rule_hash=rule.content_hash,
        outcome=payload.outcome,
        document_id=document.id if document else None,
        note=note,
        verified_by_user_id=context.user_id,
    )
    session.add(row)
    await session.flush()
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type=f"compliance.{payload.outcome.value}",
        entity_type="job",
        entity_id=job.id,
        detail={
            "rule_id": rule.id,
            "rule_hash": rule.content_hash,
            "document_id": str(document.id) if document else None,
            "document_sha256": document.sha256_checksum if document else None,
            "note": note,
        },
    )
    return await _response(session, job)
