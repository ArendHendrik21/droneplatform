"""organization_exports: the whole organization's dossier as one archive

PROJECT_SPEC.md §22; docs/adr/0019-organization-export.md.

One row per requested export. Built by a background task; the archive is
stored like any other file, with its SHA-256. The application role may
INSERT and SELECT, and UPDATE only the columns the task fills in when it
finishes. No DELETE: an export, once made, stays on record.

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from rls_helpers import APP_ROLE, apply_standard_tenant_rls
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE TYPE organization_export_status AS ENUM ('pending', 'ready', 'failed')")
    op.create_table(
        "organization_exports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "requested_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "status",
            postgresql.ENUM(
                "pending", "ready", "failed", name="organization_export_status", create_type=False
            ),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("storage_key", sa.String(500), nullable=True),
        sa.Column("sha256", sa.String(64), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("summary", postgresql.JSONB(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "(status = 'ready') = (storage_key IS NOT NULL AND sha256 IS NOT NULL)",
            name="ck_organization_exports_ready_has_file",
        ),
    )
    op.create_index("ix_organization_exports_organization_id", "organization_exports", ["organization_id"])
    apply_standard_tenant_rls("organization_exports")
    op.execute(f"GRANT SELECT, INSERT ON organization_exports TO {APP_ROLE}")
    op.execute(
        "GRANT UPDATE (status, finished_at, storage_key, sha256, size_bytes, summary, error) "
        f"ON organization_exports TO {APP_ROLE}"
    )
    op.execute(f"REVOKE DELETE ON organization_exports FROM {APP_ROLE}")


def downgrade() -> None:
    op.drop_table("organization_exports")
    op.execute("DROP TYPE organization_export_status")
