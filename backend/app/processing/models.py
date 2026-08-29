import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class ProcessingRunStatus(enum.StrEnum):
    """Generic cross-domain lifecycle (ARCHITECTURE.md §17). Do not confuse with
    the business Job's status, and do not confuse ProcessingRun with Job itself.
    """

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    RETRYING = "retrying"


class FlightProcessingStage(enum.StrEnum):
    """task_type="flight_parse" stage machine (FLIGHT_DATA_SPEC.md §4). Maps onto
    ProcessingRunStatus: UPLOADED..ANALYZING and MATCHING -> RUNNING,
    READY -> SUCCEEDED, *_FAILED -> FAILED.

    MATCHING/MATCHING_FAILED (ADR 0002 decision 1) are used only for an
    enrichment (e.g. XLSX) source file: MATCHING runs between PARSING and
    NORMALIZING, attempting to resolve each row to an existing Flight.
    MATCHING_FAILED is reached when any row in the file is left AMBIGUOUS or
    UNMATCHED (see app.flights.normalization.matching) - rows that DID
    resolve are still committed; this is not a full-file error state, but per
    the existing *_FAILED -> FAILED convention there is no third status to
    express "partially resolved, needs attention" without inventing a new
    top-level ProcessingRunStatus value shared by every task type (see the ADR).
    """

    UPLOADED = "uploaded"
    VALIDATING = "validating"
    IDENTIFIED = "identified"
    PARSING = "parsing"
    MATCHING = "matching"
    NORMALIZING = "normalizing"
    VALIDATING_DATA = "validating_data"
    ANALYZING = "analyzing"
    READY = "ready"
    VALIDATION_FAILED = "validation_failed"
    PARSE_FAILED = "parse_failed"
    MATCHING_FAILED = "matching_failed"
    NORMALIZATION_FAILED = "normalization_failed"
    ANALYSIS_FAILED = "analysis_failed"


FAILURE_STAGES = frozenset(
    {
        FlightProcessingStage.VALIDATION_FAILED,
        FlightProcessingStage.PARSE_FAILED,
        FlightProcessingStage.MATCHING_FAILED,
        FlightProcessingStage.NORMALIZATION_FAILED,
        FlightProcessingStage.ANALYSIS_FAILED,
    }
)


class ProcessingRun(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin, Base):
    """The single cross-domain background-execution entity (ARCHITECTURE.md §17).
    Authoritative status ledger - Celery/Redis is orchestration only, never the
    source of truth for what happened.
    """

    __tablename__ = "processing_runs"

    task_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    status: Mapped[ProcessingRunStatus] = mapped_column(
        pg_enum(ProcessingRunStatus, name="processing_run_status"),
        nullable=False,
        default=ProcessingRunStatus.PENDING,
        server_default=ProcessingRunStatus.PENDING.value,
    )
    stage: Mapped[FlightProcessingStage | None] = mapped_column(
        pg_enum(FlightProcessingStage, name="flight_processing_stage"),
        nullable=True,
    )

    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3, server_default="3")

    source_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("flight_source_files.id", ondelete="CASCADE"), nullable=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=True
    )

    parser_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    calculation_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result_dataset_version: Mapped[int | None] = mapped_column(Integer, nullable=True)

    error: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
