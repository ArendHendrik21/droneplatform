"""flight_source_files, processing_runs, flights, flight_value_provenance

Revision ID: 0004
Revises: 0003
Create Date: 2026-08-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from geoalchemy2 import Geometry
from rls_helpers import apply_standard_tenant_rls, grant_standard_crud
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _timestamp_columns() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
    ]


SOURCE_FORMAT_VALUES = ("dji_kml", "dji_kmz", "xag_kml", "xag_kmz", "unknown")
PROCESSING_RUN_STATUS_VALUES = ("pending", "running", "succeeded", "failed", "retrying")
FLIGHT_PROCESSING_STAGE_VALUES = (
    "uploaded", "validating", "identified", "parsing", "normalizing", "validating_data",
    "analyzing", "ready", "validation_failed", "parse_failed", "normalization_failed", "analysis_failed",
)
DERIVATION_TYPE_VALUES = ("source", "calculated", "inferred", "user_entered", "external_reference")


def upgrade() -> None:
    op.execute(f"CREATE TYPE source_format AS ENUM {SOURCE_FORMAT_VALUES}")
    op.execute(f"CREATE TYPE processing_run_status AS ENUM {PROCESSING_RUN_STATUS_VALUES}")
    op.execute(f"CREATE TYPE flight_processing_stage AS ENUM {FLIGHT_PROCESSING_STAGE_VALUES}")
    op.execute(f"CREATE TYPE derivation_type AS ENUM {DERIVATION_TYPE_VALUES}")

    def source_format_col() -> postgresql.ENUM:
        return postgresql.ENUM(*SOURCE_FORMAT_VALUES, name="source_format", create_type=False)

    op.create_table(
        "flight_source_files",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        *_timestamp_columns(),
        sa.Column(
            "organization_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column(
            "job_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column(
            "uploader_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("original_filename", sa.String(500), nullable=False),
        sa.Column("mime_type", sa.String(200), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256_checksum", sa.String(64), nullable=False),
        sa.Column("storage_key", sa.String(1000), nullable=False, unique=True),
        sa.Column("source_format", source_format_col(), nullable=False, server_default="unknown"),
        sa.Column(
            "duplicate_of_file_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("flight_source_files.id", ondelete="SET NULL"), nullable=True,
        ),
    )
    op.create_index("ix_flight_source_files_organization_id", "flight_source_files", ["organization_id"])
    op.create_index("ix_flight_source_files_job_id", "flight_source_files", ["job_id"])
    op.create_index("ix_flight_source_files_sha256_checksum", "flight_source_files", ["sha256_checksum"])
    apply_standard_tenant_rls("flight_source_files")
    grant_standard_crud("flight_source_files")

    op.create_table(
        "processing_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        *_timestamp_columns(),
        sa.Column(
            "organization_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("task_type", sa.String(50), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(
                *PROCESSING_RUN_STATUS_VALUES, name="processing_run_status", create_type=False
            ),
            nullable=False, server_default="pending",
        ),
        sa.Column(
            "stage",
            postgresql.ENUM(
                *FLIGHT_PROCESSING_STAGE_VALUES, name="flight_processing_stage", create_type=False
            ),
            nullable=True,
        ),
        sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column(
            "source_file_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("flight_source_files.id", ondelete="CASCADE"), nullable=True,
        ),
        sa.Column(
            "job_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=True,
        ),
        sa.Column("parser_version", sa.String(50), nullable=True),
        sa.Column("calculation_version", sa.Integer(), nullable=True),
        sa.Column("result_dataset_version", sa.Integer(), nullable=True),
        sa.Column("error", postgresql.JSONB(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_processing_runs_organization_id", "processing_runs", ["organization_id"])
    op.create_index("ix_processing_runs_task_type", "processing_runs", ["task_type"])
    apply_standard_tenant_rls("processing_runs")
    grant_standard_crud("processing_runs")

    op.create_table(
        "flights",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        *_timestamp_columns(),
        sa.Column(
            "organization_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column(
            "job_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column(
            "source_file_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("flight_source_files.id", ondelete="RESTRICT"), nullable=False, unique=True,
        ),
        sa.Column(
            "processing_run_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("processing_runs.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column("source_format", source_format_col(), nullable=False),
        sa.Column("parser_version", sa.String(50), nullable=False),
        sa.Column("result_dataset_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("aircraft_manufacturer", sa.String(100), nullable=True),
        sa.Column("aircraft_model", sa.String(100), nullable=True),
        sa.Column("aircraft_identifier", sa.String(100), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_seconds", sa.Numeric(12, 3), nullable=True),
        sa.Column("route_geometry", Geometry(geometry_type="MULTILINESTRING", srid=4326), nullable=True),
        sa.Column(
            "field_boundary_geometry", Geometry(geometry_type="MULTIPOLYGON", srid=4326), nullable=True
        ),
        sa.Column("coverage_geometry", Geometry(geometry_type="MULTIPOLYGON", srid=4326), nullable=True),
        sa.Column("task_type", sa.String(100), nullable=True),
        sa.Column("task_metadata", postgresql.JSONB(), nullable=True),
        sa.Column("application_product", sa.String(200), nullable=True),
        sa.Column("application_dosage_value", sa.Numeric(12, 4), nullable=True),
        sa.Column("application_dosage_unit", sa.String(30), nullable=True),
        sa.Column("application_volume_liters", sa.Numeric(12, 3), nullable=True),
        sa.Column("field_area_m2", sa.Numeric(14, 3), nullable=True),
        sa.Column("covered_area_m2", sa.Numeric(14, 3), nullable=True),
        sa.Column("coverage_percentage", sa.Numeric(5, 2), nullable=True),
        sa.Column("uncovered_area_m2", sa.Numeric(14, 3), nullable=True),
        sa.Column("calculation_crs", sa.String(20), nullable=True),
        sa.Column("analysis_algorithm_version", sa.Integer(), nullable=True),
        sa.Column("source_specific_data", postgresql.JSONB(), nullable=True),
        sa.Column("quality_warnings", postgresql.JSONB(), nullable=False, server_default="[]"),
    )
    op.create_index("ix_flights_organization_id", "flights", ["organization_id"])
    op.create_index("ix_flights_job_id", "flights", ["job_id"])
    op.execute("CREATE INDEX ix_flights_route_geometry ON flights USING GIST (route_geometry)")
    op.execute(
        "CREATE INDEX ix_flights_field_boundary_geometry ON flights USING GIST (field_boundary_geometry)"
    )
    op.execute("CREATE INDEX ix_flights_coverage_geometry ON flights USING GIST (coverage_geometry)")
    apply_standard_tenant_rls("flights")
    grant_standard_crud("flights")

    op.create_table(
        "flight_value_provenance",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column(
            "flight_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("flights.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("field_name", sa.String(100), nullable=False),
        sa.Column(
            "source_file_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("flight_source_files.id", ondelete="SET NULL"), nullable=True,
        ),
        sa.Column("source_format", sa.String(50), nullable=True),
        sa.Column("source_field", sa.String(200), nullable=True),
        sa.Column("source_value", sa.String(500), nullable=True),
        sa.Column("source_unit", sa.String(30), nullable=True),
        sa.Column("normalized_value", sa.String(200), nullable=True),
        sa.Column("normalized_unit", sa.String(30), nullable=True),
        sa.Column(
            "derivation_type",
            postgresql.ENUM(*DERIVATION_TYPE_VALUES, name="derivation_type", create_type=False),
            nullable=False,
        ),
        sa.Column("calculation_method", sa.String(200), nullable=True),
        sa.Column("calculation_version", sa.Integer(), nullable=True),
        sa.Column("calculation_crs", sa.String(20), nullable=True),
        sa.Column("parser_version", sa.String(50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_flight_value_provenance_organization_id", "flight_value_provenance", ["organization_id"]
    )
    op.create_index("ix_flight_value_provenance_flight_id", "flight_value_provenance", ["flight_id"])
    apply_standard_tenant_rls("flight_value_provenance")
    grant_standard_crud("flight_value_provenance")


def downgrade() -> None:
    op.drop_table("flight_value_provenance")
    op.drop_table("flights")
    op.drop_table("processing_runs")
    op.drop_table("flight_source_files")
    op.execute("DROP TYPE derivation_type")
    op.execute("DROP TYPE flight_processing_stage")
    op.execute("DROP TYPE processing_run_status")
    op.execute("DROP TYPE source_format")
