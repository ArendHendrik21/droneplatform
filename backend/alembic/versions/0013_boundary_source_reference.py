"""property_boundaries.source_reference

A boundary imported from an external register (first: BRP Gewaspercelen,
RVO via PDOK) records where it came from and which edition - register,
year, status, the register's own id - so the version stays traceable when
the register changes next year (ARCHITECTURE.md §22: external reference
data must be versioned). Nullable: drawn, pasted-GeoJSON and
flight-derived boundaries have no external source.

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-22
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("property_boundaries", sa.Column("source_reference", sa.String(300), nullable=True))


def downgrade() -> None:
    op.drop_column("property_boundaries", "source_reference")
