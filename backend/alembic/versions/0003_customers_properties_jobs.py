"""customers, properties, jobs

Revision ID: 0003
Revises: 0002
Create Date: 2026-08-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from geoalchemy2 import Geometry
from rls_helpers import apply_standard_tenant_rls, grant_standard_crud
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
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


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        *_timestamp_columns(),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("contact_email", sa.String(320), nullable=True),
        sa.Column("contact_phone", sa.String(50), nullable=True),
    )
    op.create_index("ix_customers_organization_id", "customers", ["organization_id"])
    apply_standard_tenant_rls("customers")
    grant_standard_crud("customers")

    op.create_table(
        "properties",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        *_timestamp_columns(),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("boundary", Geometry(geometry_type="MULTIPOLYGON", srid=4326), nullable=True),
    )
    op.create_index("ix_properties_organization_id", "properties", ["organization_id"])
    op.execute("CREATE INDEX ix_properties_boundary ON properties USING GIST (boundary)")
    apply_standard_tenant_rls("properties")
    grant_standard_crud("properties")

    op.execute("CREATE TYPE job_status AS ENUM ('open', 'completed')")
    op.create_table(
        "jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        *_timestamp_columns(),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("reference", sa.String(200), nullable=False),
        sa.Column(
            "customer_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("customers.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "property_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("properties.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "status",
            postgresql.ENUM("open", "completed", name="job_status", create_type=False),
            nullable=False,
            server_default="open",
        ),
    )
    op.create_index("ix_jobs_organization_id", "jobs", ["organization_id"])
    apply_standard_tenant_rls("jobs")
    grant_standard_crud("jobs")


def downgrade() -> None:
    op.drop_table("jobs")
    op.execute("DROP TYPE job_status")
    op.drop_table("properties")
    op.drop_table("customers")
