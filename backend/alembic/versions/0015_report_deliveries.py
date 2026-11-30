"""report_deliveries: the recorded, immutable delivery of a report version

PROJECT_SPEC.md §15, ARCHITECTURE.md §23, SECURITY.md §12;
docs/adr/0008-report-delivery.md.

1. `report_deliveries`: one row per delivery of one customer report
   version - recipient, channel, sent_at, the version and PDF checksum it
   delivered, and, for a share link, its expiry and when it was opened.
   Tenant RLS. The application role may INSERT and SELECT, and UPDATE only
   the columns that legitimately change after sending (opened, revoked) -
   column-level grants, so what was delivered, to whom and when can never
   be rewritten. No DELETE.

2. `report_link_tokens`: the SHA-256 of each share-link token with the
   delivery and organization it belongs to. Opening a link happens without
   a login, so there is no organization context yet; the token's
   organization is resolved by `resolve_report_link(token_hash)`, a
   SECURITY DEFINER function that returns at most the one matching row.
   The application role may INSERT tokens but cannot read the table: it
   cannot list other organizations' links. The token itself is never
   stored.

Revision ID: 0015
Revises: 0014
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from rls_helpers import APP_ROLE, apply_standard_tenant_rls
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "CREATE TYPE report_delivery_channel AS ENUM ('share_link', 'pdf_sent_by_operator', 'handed_over')"
    )
    op.create_table(
        "report_deliveries",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "report_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("customer_reports.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("report_version", sa.Integer(), nullable=False),
        sa.Column("pdf_sha256", sa.String(64), nullable=False),
        sa.Column(
            "channel",
            postgresql.ENUM(
                "share_link", "pdf_sent_by_operator", "handed_over",
                name="report_delivery_channel", create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("recipient", sa.String(320), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("link_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_opened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("open_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "revoked_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        # A share link always has an expiry; the other channels have no link.
        sa.CheckConstraint(
            "(channel = 'share_link') = (link_expires_at IS NOT NULL)",
            name="ck_report_deliveries_link_expiry",
        ),
        sa.CheckConstraint("open_count >= 0", name="ck_report_deliveries_open_count"),
    )
    op.create_index("ix_report_deliveries_organization_id", "report_deliveries", ["organization_id"])
    op.create_index("ix_report_deliveries_report_id", "report_deliveries", ["report_id"])
    op.create_index("ix_report_deliveries_job_id", "report_deliveries", ["job_id"])
    apply_standard_tenant_rls("report_deliveries")
    op.execute(f"GRANT SELECT, INSERT ON report_deliveries TO {APP_ROLE}")
    op.execute(
        "GRANT UPDATE (opened_at, last_opened_at, open_count, revoked_at, revoked_by_user_id) "
        f"ON report_deliveries TO {APP_ROLE}"
    )
    op.execute(f"REVOKE DELETE ON report_deliveries FROM {APP_ROLE}")

    op.create_table(
        "report_link_tokens",
        sa.Column("token_sha256", sa.String(64), primary_key=True),
        sa.Column(
            "delivery_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("report_deliveries.id", ondelete="RESTRICT"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
    )
    op.execute(f"REVOKE ALL ON report_link_tokens FROM {APP_ROLE}")
    op.execute(f"GRANT INSERT ON report_link_tokens TO {APP_ROLE}")
    op.execute(
        """
        CREATE FUNCTION resolve_report_link(p_token_sha256 text)
        RETURNS TABLE (delivery_id uuid, organization_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT t.delivery_id, t.organization_id
            FROM report_link_tokens t
            WHERE t.token_sha256 = p_token_sha256
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION resolve_report_link(text) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION resolve_report_link(text) TO {APP_ROLE}")


def downgrade() -> None:
    op.execute("DROP FUNCTION resolve_report_link(text)")
    op.drop_table("report_link_tokens")
    op.drop_table("report_deliveries")
    op.execute("DROP TYPE report_delivery_channel")
