"""flight_type on flights

PROJECT_SPEC.md §3, §9, §11, §24; FLIGHT_DATA_SPEC.md §7. Every Flight is
either `reconnaissance` or `application`; this determines whether missing
application/coverage data is a quality warning (FLIGHT_DATA_SPEC.md §14).

Existing-row migration: every Flight in this database was produced by the
current DJI/XAG KML/KMZ parsers (app/flights/parsers/generic.py), which only
ever extract spray/spread-mission data - there is no parser code path today
that could have produced a reconnaissance-type flight, and no source field
these parsers read distinguishes survey/mapping flights from spray/spread
ones (see app.flights.normalization.service.determine_flight_type). Every
existing row is therefore backfilled to 'application' explicitly below, not
left to guess - this is the exact simplification PROJECT_SPEC.md §24 (MVP
Boundary) permits: "The first vertical slice may treat every imported
flight as flight_type = application ... reconnaissance flights ... build
outward afterward."

Revision ID: 0009
Revises: 0008
Create Date: 2026-09-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE TYPE flight_type AS ENUM ('reconnaissance', 'application')")

    # Added nullable first so the explicit backfill below is a real UPDATE
    # over existing rows, not an implicit default silently applied to them -
    # see the module docstring for why 'application' is the correct value
    # for every row that exists today.
    op.add_column(
        "flights",
        sa.Column(
            "flight_type",
            postgresql.ENUM("reconnaissance", "application", name="flight_type", create_type=False),
            nullable=True,
        ),
    )
    op.execute("UPDATE flights SET flight_type = 'application' WHERE flight_type IS NULL")
    op.alter_column("flights", "flight_type", nullable=False, server_default="application")


def downgrade() -> None:
    op.drop_column("flights", "flight_type")
    op.execute("DROP TYPE flight_type")
