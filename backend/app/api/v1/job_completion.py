"""Job completion (PROJECT_SPEC.md §18; docs/adr/0011-job-completion.md).

GET shows what is still open. Completing is explicit: the operator sends the
codes of the open points they accept, and the request is refused when that
list no longer matches what is open now (the dossier changed since they
looked). Nothing blocks completion; what was open is recorded with it.
Reopening is also explicit and needs a reason. Both are audit events.
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record_audit_event
from app.auth.context import RequestContext
from app.auth.dependencies import require_staff_role
from app.jobs import completion
from app.jobs.models import Job, JobCompletion, JobStatus
from app.shared.db import get_db_session

router = APIRouter(tags=["job-completion"])


class CheckResponse(BaseModel):
    code: str
    label: str
    state: completion.CheckState
    text: str


class OpenItem(BaseModel):
    code: str
    text: str


class CompletionRecord(BaseModel):
    id: uuid.UUID
    completed_at: datetime
    completed_by_user_id: uuid.UUID | None
    note: str | None
    open_items: list[OpenItem]
    reopened_at: datetime | None
    reopened_by_user_id: uuid.UUID | None
    reopen_reason: str | None


class CompletionResponse(BaseModel):
    job_id: uuid.UUID
    status: JobStatus
    checks: list[CheckResponse]
    current: CompletionRecord | None
    history: list[CompletionRecord]


class CompleteRequest(BaseModel):
    # The open points the operator saw and accepts; must equal what is open now.
    acknowledged: list[str] = Field(default_factory=list, max_length=20)
    note: str | None = Field(default=None, max_length=2000)


class ReopenRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)


async def _job_or_404(session: AsyncSession, job_id: uuid.UUID) -> Job:
    job = (await session.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    return job


def _record(row: JobCompletion) -> CompletionRecord:
    return CompletionRecord(
        id=row.id,
        completed_at=row.completed_at,
        completed_by_user_id=row.completed_by_user_id,
        note=row.note,
        open_items=[OpenItem(**item) for item in row.open_items],
        reopened_at=row.reopened_at,
        reopened_by_user_id=row.reopened_by_user_id,
        reopen_reason=row.reopen_reason,
    )


async def _response(session: AsyncSession, job: Job) -> CompletionResponse:
    checks = await completion.evaluate(session, job)
    rows = (
        (
            await session.execute(
                select(JobCompletion)
                .where(JobCompletion.job_id == job.id)
                .order_by(JobCompletion.completed_at.desc())
            )
        )
        .scalars()
        .all()
    )
    current = next((r for r in rows if r.reopened_at is None), None)
    return CompletionResponse(
        job_id=job.id,
        status=job.status,
        checks=[CheckResponse(code=c.code, label=c.label, state=c.state, text=c.text) for c in checks],
        current=_record(current) if current else None,
        history=[_record(r) for r in rows],
    )


@router.get("/jobs/{job_id}/completion", response_model=CompletionResponse)
async def get_completion(
    job_id: uuid.UUID,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> CompletionResponse:
    return await _response(session, await _job_or_404(session, job_id))


@router.post("/jobs/{job_id}/complete", response_model=CompletionResponse)
async def complete_job(
    job_id: uuid.UUID,
    payload: CompleteRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> CompletionResponse:
    job = await _job_or_404(session, job_id)
    if job.status == JobStatus.COMPLETED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Job is already completed")
    open_now = completion.open_items(await completion.evaluate(session, job))
    if sorted(set(payload.acknowledged)) != sorted(item["code"] for item in open_now):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "The open points changed; review them again", "open_items": open_now},
        )
    now = datetime.now(UTC)
    note = payload.note.strip() if payload.note and payload.note.strip() else None
    row = JobCompletion(
        organization_id=context.organization_id,
        job_id=job.id,
        completed_at=now,
        completed_by_user_id=context.user_id,
        note=note,
        open_items=open_now,
    )
    session.add(row)
    job.status = JobStatus.COMPLETED
    await session.flush()
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="job.completed",
        entity_type="job",
        entity_id=job.id,
        detail={"completion_id": str(row.id), "open_items": open_now, "note": note},
    )
    return await _response(session, job)


@router.post("/jobs/{job_id}/reopen", response_model=CompletionResponse)
async def reopen_job(
    job_id: uuid.UUID,
    payload: ReopenRequest,
    context: RequestContext = Depends(require_staff_role),
    session: AsyncSession = Depends(get_db_session),
) -> CompletionResponse:
    job = await _job_or_404(session, job_id)
    current = (
        await session.execute(
            select(JobCompletion).where(JobCompletion.job_id == job.id, JobCompletion.reopened_at.is_(None))
        )
    ).scalar_one_or_none()
    if job.status != JobStatus.COMPLETED or current is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Job is not completed")
    current.reopened_at = datetime.now(UTC)
    current.reopened_by_user_id = context.user_id
    current.reopen_reason = payload.reason.strip()
    job.status = JobStatus.OPEN
    await session.flush()
    await record_audit_event(
        session,
        organization_id=context.organization_id,
        actor_user_id=context.user_id,
        event_type="job.reopened",
        entity_type="job",
        entity_id=job.id,
        detail={"completion_id": str(current.id), "reason": current.reopen_reason},
    )
    return await _response(session, job)
