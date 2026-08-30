"""property_boundaries (versioned) + Job dossier fields

Property boundary is core product functionality (PROJECT_SPEC.md §3, §5, §12;
ARCHITECTURE.md §12, §15), not a bolt-on. This migration:

1. Replaces the unused `properties.boundary` plain-column decision from 0003
   (never written or read by any code) with a versioned `property_boundaries`
   table, mirroring the ProcessingRun "new attempt, never mutate" philosophy
   already established for reproducibility (ARCHITECTURE.md §17): editing a
   boundary inserts a new row and marks the previous one superseded, rather
   than overwriting geometry in place, so anything that later pins a
   calculation/report to a specific boundary version stays reproducible even
   after the operator redraws the property. "Current" is `superseded_at IS
   NULL`, enforced unique per property at the database level - no separate
   pointer column to keep in sync.
2. Adds the Job-creation fields PROJECT_SPEC.md §5 names that have no
   dependency on a not-yet-built domain (planned_date, notes,
   service_requested). `quote_status` and "relevant documents" are
   deliberately not added here - both are meaningless without the Quotes/
   Documents domains, which do not exist yet (would be orphaned columns).

Revision ID: 0008
Revises: 0007
Create Date: 2026-08-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from geoalchemy2 import Geometry
from rls_helpers import apply_standard_tenant_rls, grant_standard_crud
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # --- properties.boundary was never written or read by any code path
    # (confirmed: no from_shape/WKT write, no API read) - safe to replace. ---
    op.execute("DROP INDEX IF EXISTS ix_properties_boundary")
    op.drop_column("properties", "boundary")

    op.execute(
        "CREATE TYPE property_boundary_source AS ENUM "
        "('drawn', 'imported', 'derived_from_flight')"
    )

    op.create_table(
        "property_boundaries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "property_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("properties.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("geometry", Geometry(geometry_type="MULTIPOLYGON", srid=4326), nullable=False),
        # --- provenance, in the same conceptual vocabulary as
        # FlightValueProvenance (FLIGHT_DATA_SPEC.md §15) even though this is
        # a separate table: a boundary is one geometry value per version, not
        # many independent scalar fields, so the canonical multi-row-per-field
        # shape does not fit - these columns carry the same concepts
        # (source/derivation, calculation method+version+CRS) inline instead
        # of introducing a second differently-shaped provenance structure. ---
        sa.Column(
            "source_type",
            postgresql.ENUM(
                "drawn", "imported", "derived_from_flight",
                name="property_boundary_source", create_type=False,
            ),
            nullable=False,
        ),
        # Set only when source_type = 'derived_from_flight' - which flight's
        # field_boundary_geometry this version was copied from.
        sa.Column(
            "source_flight_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("flights.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("area_m2", sa.Numeric(14, 3), nullable=False),
        sa.Column("calculation_method", sa.String(200), nullable=False),
        sa.Column("calculation_version", sa.Integer(), nullable=False),
        sa.Column("calculation_crs", sa.String(20), nullable=False),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        # NULL = current version. Set the instant a newer version is created
        # for the same property - never updated for any other reason (a
        # boundary version's geometry/area/provenance are otherwise immutable).
        sa.Column("superseded_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_property_boundaries_organization_id", "property_boundaries", ["organization_id"])
    op.create_index("ix_property_boundaries_property_id", "property_boundaries", ["property_id"])
    op.execute("CREATE INDEX ix_property_boundaries_geometry ON property_boundaries USING GIST (geometry)")
    op.execute(
        "CREATE UNIQUE INDEX ux_property_boundaries_current "
        "ON property_boundaries (property_id) WHERE superseded_at IS NULL"
    )
    apply_standard_tenant_rls("property_boundaries")
    grant_standard_crud("property_boundaries")

    # --- Job dossier fields (PROJECT_SPEC.md §5) ---
    op.add_column("jobs", sa.Column("planned_date", sa.Date(), nullable=True))
    op.add_column("jobs", sa.Column("notes", sa.Text(), nullable=True))
    op.add_column("jobs", sa.Column("service_requested", sa.String(200), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "service_requested")
    op.drop_column("jobs", "notes")
    op.drop_column("jobs", "planned_date")

    op.drop_table("property_boundaries")
    op.execute("DROP TYPE property_boundary_source")

    op.add_column(
        "properties",
        sa.Column("boundary", Geometry(geometry_type="MULTIPOLYGON", srid=4326), nullable=True),
    )
    op.execute("CREATE INDEX ix_properties_boundary ON properties USING GIST (boundary)")
