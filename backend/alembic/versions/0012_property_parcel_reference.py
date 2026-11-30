"""properties.parcel_reference

docs/BACKLOG.md ("Parcel reference from the property"): Annex A item 4 of
Regulation (EU) 2023/564 asks for the parcel - the IACS land unit, or the
Member State's alternative - on every record, and a parcel does not
change between sprayings. The operator now enters it once on the Property
and new Application records inherit it. Nullable: plenty of properties
are not registered parcels (or not yet looked up). Standard tenant RLS and
grants on properties already cover the new column.

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-22
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("properties", sa.Column("parcel_reference", sa.String(200), nullable=True))


def downgrade() -> None:
    op.drop_column("properties", "parcel_reference")
