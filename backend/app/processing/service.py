import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.processing.models import (
    FAILURE_STAGES,
    FlightProcessingStage,
    ProcessingRun,
    ProcessingRunStatus,
)

STAGE_TO_STATUS: dict[FlightProcessingStage, ProcessingRunStatus] = {
    FlightProcessingStage.UPLOADED: ProcessingRunStatus.RUNNING,
    FlightProcessingStage.VALIDATING: ProcessingRunStatus.RUNNING,
    FlightProcessingStage.IDENTIFIED: ProcessingRunStatus.RUNNING,
    FlightProcessingStage.PARSING: ProcessingRunStatus.RUNNING,
    FlightProcessingStage.MATCHING: ProcessingRunStatus.RUNNING,
    FlightProcessingStage.NORMALIZING: ProcessingRunStatus.RUNNING,
    FlightProcessingStage.VALIDATING_DATA: ProcessingRunStatus.RUNNING,
    FlightProcessingStage.ANALYZING: ProcessingRunStatus.RUNNING,
    FlightProcessingStage.READY: ProcessingRunStatus.SUCCEEDED,
    FlightProcessingStage.VALIDATION_FAILED: ProcessingRunStatus.FAILED,
    FlightProcessingStage.PARSE_FAILED: ProcessingRunStatus.FAILED,
    FlightProcessingStage.MATCHING_FAILED: ProcessingRunStatus.FAILED,
    FlightProcessingStage.NORMALIZATION_FAILED: ProcessingRunStatus.FAILED,
    FlightProcessingStage.ANALYSIS_FAILED: ProcessingRunStatus.FAILED,
}


async def create_processing_run(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    task_type: str,
    source_file_id: uuid.UUID | None = None,
    job_id: uuid.UUID | None = None,
    max_attempts: int = 3,
) -> ProcessingRun:
    run = ProcessingRun(
        organization_id=organization_id,
        task_type=task_type,
        status=ProcessingRunStatus.PENDING,
        source_file_id=source_file_id,
        job_id=job_id,
        max_attempts=max_attempts,
    )
    session.add(run)
    await session.flush()
    return run


async def get_processing_run(session: AsyncSession, run_id: uuid.UUID) -> ProcessingRun | None:
    """populate_existing forces a real query even if this run is already in the
    session's identity map (e.g. a Celery task advanced it in its own session/
    transaction since this one last saw it) - a status check must never return
    a stale cached row.
    """
    return await session.get(ProcessingRun, run_id, populate_existing=True)


async def mark_stage(
    session: AsyncSession,
    run_id: uuid.UUID,
    stage: FlightProcessingStage,
    *,
    error: dict | None = None,
) -> ProcessingRun:
    """Advance a ProcessingRun's stage/status. Called once per transaction
    (ARCHITECTURE.md §17) so intermediate progress is visible to API callers
    polling status mid-processing, not only at the end.
    """
    run = await session.get(ProcessingRun, run_id)
    if run is None:
        raise ValueError(f"ProcessingRun {run_id} not found in current tenant context")

    run.stage = stage
    run.status = STAGE_TO_STATUS[stage]
    if run.started_at is None and run.status == ProcessingRunStatus.RUNNING:
        run.started_at = datetime.now(UTC)
    if stage in FAILURE_STAGES:
        run.error = error
        run.finished_at = datetime.now(UTC)
    elif stage == FlightProcessingStage.READY:
        run.finished_at = datetime.now(UTC)

    await session.flush()
    return run


async def start_new_attempt(session: AsyncSession, run_id: uuid.UUID) -> ProcessingRun:
    """Used when reprocessing (FLIGHT_DATA_SPEC.md §17): increments attempt count
    on the same ProcessingRun row and resets terminal fields.
    """
    run = await session.get(ProcessingRun, run_id)
    if run is None:
        raise ValueError(f"ProcessingRun {run_id} not found in current tenant context")
    run.attempt += 1
    run.status = ProcessingRunStatus.PENDING
    run.stage = None
    run.error = None
    run.started_at = None
    run.finished_at = None
    await session.flush()
    return run


async def list_processing_runs_for_source_file(
    session: AsyncSession, source_file_id: uuid.UUID
) -> list[ProcessingRun]:
    result = await session.execute(
        select(ProcessingRun)
        .where(ProcessingRun.source_file_id == source_file_id)
        .order_by(ProcessingRun.created_at.desc())
    )
    return list(result.scalars().all())


async def set_run_status(
    session: AsyncSession,
    run_id: uuid.UUID,
    status: ProcessingRunStatus,
    *,
    error: dict | None = None,
) -> ProcessingRun:
    """Status change for task types without a stage machine of their own
    (e.g. "report_generate"); the flight pipeline keeps using mark_stage."""
    run = await session.get(ProcessingRun, run_id)
    if run is None:
        raise ValueError(f"ProcessingRun {run_id} not found in current tenant context")
    now = datetime.now(UTC)
    run.status = status
    if status == ProcessingRunStatus.RUNNING and run.started_at is None:
        run.started_at = now
    if status in (ProcessingRunStatus.SUCCEEDED, ProcessingRunStatus.FAILED):
        run.finished_at = now
        run.error = error
    await session.flush()
    return run
