import enum
import uuid
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import DateTime, ForeignKey, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.flights.ingestion.models import SourceFormat
from app.shared.models import Base, OrganizationOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin, pg_enum


class DerivationType(enum.StrEnum):
    """FLIGHT_DATA_SPEC.md §8 - every stored value must be classified as one of these."""

    SOURCE = "source"
    CALCULATED = "calculated"
    INFERRED = "inferred"
    USER_ENTERED = "user_entered"
    EXTERNAL_REFERENCE = "external_reference"


class FlightType(enum.StrEnum):
    """PROJECT_SPEC.md §3, §9, §11; FLIGHT_DATA_SPEC.md §7. Determines what a
    Flight is expected to carry: `application` flights are expected to have
    application/coverage data (its absence is a quality warning);
    `reconnaissance` flights are not (see app.flights.normalization.service.
    determine_flight_type for how this is currently assigned, and why it is
    always APPLICATION for now)."""

    RECONNAISSANCE = "reconnaissance"
    APPLICATION = "application"


class FlightSourceRole(enum.StrEnum):
    """ADR 0002. PRIMARY defines the flight (geometry/timing) - at most one per
    Flight, always the source of the row with source_row_index = -1.
    ENRICHMENT adds fields to an existing Flight without redefining it.
    """

    PRIMARY = "primary"
    ENRICHMENT = "enrichment"


class FlightSourceMatchStatus(enum.StrEnum):
    """ADR 0002 decision 2. A PRIMARY link is always MATCHED (it defines its
    own Flight). An ENRICHMENT row starts UNRESOLVED-by-default outcomes:
    MATCHED (exactly one time-window candidate or a manual decision),
    AMBIGUOUS (more than one candidate - nothing merged), or UNMATCHED (zero
    candidates - nothing merged). Never silently guessed (ARCHITECTURE.md §2.4).
    """

    MATCHED = "matched"
    AMBIGUOUS = "ambiguous"
    UNMATCHED = "unmatched"


class Flight(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin, Base):
    """Normalized flight model (FLIGHT_DATA_SPEC.md §7). One row per source file,
    replaced in place by each successful reprocessing ProcessingRun; the row
    always records which ProcessingRun most recently produced it, and the
    ProcessingRun history itself provides the older-attempts trail (§17).
    All geometry is stored in WGS84 (EPSG:4326); derived numeric values are
    canonical internal units (m², m, s - FLIGHT_DATA_SPEC.md §9) with provenance
    in FlightValueProvenance.
    """

    __tablename__ = "flights"

    job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    # No source_file_id column here (ADR 0002): a Flight can now be produced
    # by a primary source file and enriched by others. The primary source
    # file is found via flight_source_links WHERE role = 'primary' - see
    # app.flights.normalization.linking for the query helper.
    processing_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("processing_runs.id", ondelete="RESTRICT"), nullable=False
    )

    source_format: Mapped[SourceFormat] = mapped_column(
        pg_enum(SourceFormat, name="source_format", create_type=False), nullable=False
    )
    parser_version: Mapped[str] = mapped_column(String(50), nullable=False)
    result_dataset_version: Mapped[int] = mapped_column(nullable=False, default=1, server_default="1")

    # PROJECT_SPEC.md §3, §9, §11; FLIGHT_DATA_SPEC.md §7. Always explicitly
    # set by app.flights.normalization.service.normalize_flight - the
    # server_default only backstops the migration backfill of pre-existing
    # rows (0009_flight_type.py), it is not a silent runtime fallback.
    flight_type: Mapped[FlightType] = mapped_column(
        pg_enum(FlightType, name="flight_type", create_type=False),
        nullable=False,
        default=FlightType.APPLICATION,
        server_default=FlightType.APPLICATION.value,
    )

    # --- aircraft ---
    aircraft_manufacturer: Mapped[str | None] = mapped_column(String(100), nullable=True)
    aircraft_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    aircraft_identifier: Mapped[str | None] = mapped_column(String(100), nullable=True)

    # --- timing (canonical: timestamps + duration in seconds) ---
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_seconds: Mapped[float | None] = mapped_column(Numeric(12, 3), nullable=True)

    # --- geometry (WGS84 / EPSG:4326 storage; ARCHITECTURE.md §15) ---
    route_geometry: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="MULTILINESTRING", srid=4326), nullable=True
    )
    field_boundary_geometry: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="MULTIPOLYGON", srid=4326), nullable=True
    )
    coverage_geometry: Mapped[object | None] = mapped_column(
        Geometry(geometry_type="MULTIPOLYGON", srid=4326), nullable=True
    )

    # --- pilot/operator (ADR 0002 decision 5) ---
    # Source-reported pilot name - personal data, distinct from any internal
    # application user (this model has no operator_id column to conflate it
    # with). Never included in the customer-facing export (app/api/v1/flights.py
    # export_flight()); GDPR erasure anonymizes this column in place
    # (SECURITY.md §22) rather than deleting the Flight row.
    pilot_name: Mapped[str | None] = mapped_column(String(200), nullable=True)

    # --- task ---
    task_type: Mapped[str | None] = mapped_column(String(100), nullable=True)
    task_metadata: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # --- application (FLIGHT_DATA_SPEC.md §13; frequently unavailable from KML alone) ---
    application_product: Mapped[str | None] = mapped_column(String(200), nullable=True)
    application_dosage_value: Mapped[float | None] = mapped_column(Numeric(12, 4), nullable=True)
    application_dosage_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)
    application_volume_liters: Mapped[float | None] = mapped_column(Numeric(12, 3), nullable=True)

    # --- coverage (FLIGHT_DATA_SPEC.md §12; canonical unit m² per §9) ---
    field_area_m2: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    covered_area_m2: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    coverage_percentage: Mapped[float | None] = mapped_column(Numeric(5, 2), nullable=True)
    uncovered_area_m2: Mapped[float | None] = mapped_column(Numeric(14, 3), nullable=True)
    calculation_crs: Mapped[str | None] = mapped_column(String(20), nullable=True)
    analysis_algorithm_version: Mapped[int | None] = mapped_column(nullable=True)

    # --- source-specific extension area, namespaced by manufacturer (§16) ---
    source_specific_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    # --- quality (§14) ---
    quality_warnings: Mapped[list] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")


class FlightValueProvenance(UUIDPrimaryKeyMixin, OrganizationOwnedMixin, Base):
    """The canonical provenance schema (FLIGHT_DATA_SPEC.md §15; ARCHITECTURE.md §14).
    There is exactly one provenance structure in this codebase - do not add another.
    """

    __tablename__ = "flight_value_provenance"

    # Exactly one of flight_id / application_record_id is set (CHECK
    # constraint ck_flight_value_provenance_one_parent, migration 0010): the
    # same canonical structure carries provenance for a Flight's values and
    # for a job-level Application record's values
    # (docs/adr/0005-application-record.md §3). The class keeps its original
    # name to avoid an unrelated rename across the codebase.
    flight_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("flights.id", ondelete="CASCADE"), nullable=True, index=True
    )
    application_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("application_records.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    field_name: Mapped[str] = mapped_column(String(100), nullable=False)

    source_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("flight_source_files.id", ondelete="SET NULL"), nullable=True
    )
    source_format: Mapped[str | None] = mapped_column(String(50), nullable=True)
    source_field: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source_value: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)

    normalized_value: Mapped[str | None] = mapped_column(String(200), nullable=True)
    normalized_unit: Mapped[str | None] = mapped_column(String(30), nullable=True)

    derivation_type: Mapped[DerivationType] = mapped_column(
        pg_enum(DerivationType, name="derivation_type"), nullable=False
    )
    calculation_method: Mapped[str | None] = mapped_column(String(200), nullable=True)
    calculation_version: Mapped[int | None] = mapped_column(nullable=True)
    calculation_crs: Mapped[str | None] = mapped_column(String(20), nullable=True)
    parser_version: Mapped[str | None] = mapped_column(String(50), nullable=True)

    # Append-only: no updated_at. A correction is a new provenance row, not an edit.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class FlightTrackPoint(UUIDPrimaryKeyMixin, OrganizationOwnedMixin, Base):
    """One verified as-flown observation from a source gx:Track (position,
    altitude where present, and a real recorded timestamp) - see the
    docstring in alembic/versions/0006_flight_track_points.py for why this
    exists as its own additive table rather than changing route_geometry.
    Never populated from a plain, untimed <LineString> - only a gx:Track
    gives a genuine per-point timestamp to preserve.
    """

    __tablename__ = "flight_track_points"

    flight_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("flights.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sequence_index: Mapped[int] = mapped_column(nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    position: Mapped[object] = mapped_column(Geometry(geometry_type="POINT", srid=4326), nullable=False)
    altitude_m: Mapped[float | None] = mapped_column(Numeric(8, 3), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class FlightSourceLink(UUIDPrimaryKeyMixin, TimestampMixin, OrganizationOwnedMixin, Base):
    """The sole record of which source file(s) produced or enriched a Flight
    (ADR 0002 decision 1) - replaces the old unique Flight.source_file_id.

    source_row_index is -1 for a whole-file PRIMARY relationship (a KML parses
    to exactly one flight) and the 0-based row number within an ENRICHMENT
    file otherwise (one Excel file can enrich many Flights, one per row - see
    the ADR's "why a row-granular link table" section). UNIQUE(source_file_id,
    source_row_index) means every row-or-file has exactly one resolution
    record, updated in place on reprocessing rather than duplicated.
    """

    __tablename__ = "flight_source_links"

    source_file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("flight_source_files.id", ondelete="CASCADE"), nullable=False
    )
    flight_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("flights.id", ondelete="CASCADE"), nullable=True, index=True
    )
    role: Mapped[FlightSourceRole] = mapped_column(
        pg_enum(FlightSourceRole, name="flight_source_role"), nullable=False
    )
    source_row_index: Mapped[int] = mapped_column(nullable=False, default=-1, server_default="-1")
    match_status: Mapped[FlightSourceMatchStatus] = mapped_column(
        pg_enum(FlightSourceMatchStatus, name="flight_source_match_status"), nullable=False
    )
    match_method: Mapped[str | None] = mapped_column(String(100), nullable=True)
    match_candidate_flight_ids: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    # The enrichment row's raw columns, so a later manual match never needs to
    # re-open/re-parse the source file (ADR 0002). Null for PRIMARY links.
    raw_row_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    matched_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    processing_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("processing_runs.id", ondelete="SET NULL"), nullable=True
    )
