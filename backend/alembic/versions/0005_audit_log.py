"""audit_log (append-only)

Revision ID: 0005
Revises: 0004
Create Date: 2026-08-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from rls_helpers import TENANT_ID_EXPR, grant_append_only
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"), nullable=False,
        ),
        sa.Column(
            "actor_user_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=True,
        ),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("entity_type", sa.String(100), nullable=True),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("detail", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_audit_log_organization_id", "audit_log", ["organization_id"])
    op.create_index("ix_audit_log_event_type", "audit_log", ["event_type"])

    op.execute("ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_log FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation_select ON audit_log FOR SELECT USING ({TENANT_ID_EXPR})")
    op.execute(f"CREATE POLICY tenant_isolation_insert ON audit_log FOR INSERT WITH CHECK ({TENANT_ID_EXPR})")
    # Deliberately no UPDATE/DELETE policy: app_user has no UPDATE/DELETE grant
    # on this table at all (below), so there is nothing for such a policy to
    # govern (ARCHITECTURE.md §21, SECURITY.md §14).
    grant_append_only("audit_log")


def downgrade() -> None:
    op.drop_table("audit_log")
