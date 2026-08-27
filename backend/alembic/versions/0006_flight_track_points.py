"""flight_track_points

Additive telemetry-preservation table (FLIGHT_DATA_SPEC.md §7, §11;
ARCHITECTURE.md §2.3, §9): the only source structure that gives a verified
per-point observation is a gx:Track (position + altitude + a real recorded
timestamp) - this table preserves exactly that, without changing
flights.route_geometry or any existing behavior. Deliberately does not
attempt to distinguish a planned route from an actual flown track at the
model level yet (see commit message / conversation for the reasoning); that
question is deferred until real operator source files are available.

Revision ID: 0006
Revises: 0005
Create Date: 2026-08-27
"""

from collections.abc import Sequence

import sqlalchemy as sa
from geoalchemy2 import Geometry
from rls_helpers import apply_standard_tenant_rls, grant_standard_crud
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "flight_track_points",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "organization_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column(
            "flight_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("flights.id", ondelete="CASCADE"), nullable=False,
        ),
        # Explicit order, not inferred from recorded_at - a source could in
        # principle contain duplicate or non-monotonic timestamps.
        sa.Column("sequence_index", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("position", Geometry(geometry_type="POINT", srid=4326), nullable=False),
        # Nullable, never defaulted to 0 - missing altitude is not the same
        # as an altitude of zero (ARCHITECTURE.md §2.4).
        sa.Column("altitude_m", sa.Numeric(8, 3), nullable=True),
        sa.UniqueConstraint("flight_id", "sequence_index", name="uq_flight_track_points_flight_sequence"),
    )
    op.create_index("ix_flight_track_points_organization_id", "flight_track_points", ["organization_id"])
    op.create_index("ix_flight_track_points_flight_id", "flight_track_points", ["flight_id"])
    op.execute("CREATE INDEX ix_flight_track_points_position ON flight_track_points USING GIST (position)")
    apply_standard_tenant_rls("flight_track_points")
    grant_standard_crud("flight_track_points")


def downgrade() -> None:
    op.drop_table("flight_track_points")
