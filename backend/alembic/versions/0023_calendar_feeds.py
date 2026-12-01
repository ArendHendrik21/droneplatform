"""calendar_feeds: a revocable calendar subscription link per user

docs/adr/0017-expiry-calendar.md; SECURITY.md §12.

1. `calendar_feeds`: one row per subscription link - who made it, when, when
   it was revoked, and how often a calendar fetched it. Tenant RLS. The
   application role may INSERT and SELECT, and UPDATE only the revoke and
   fetch columns. No DELETE. At most one active link per user and
   organization.

2. `calendar_feed_tokens`: the SHA-256 of each link token with its feed and
   organization. A calendar fetches the link without a login, so the
   organization is resolved by `resolve_calendar_feed(token_hash)`, a
   SECURITY DEFINER function returning at most the one matching row. The
   application role may INSERT tokens but cannot read the table. The token
   itself is never stored.

Revision ID: 0023
Revises: 0022
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from rls_helpers import APP_ROLE, apply_standard_tenant_rls
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "calendar_feeds",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "revoked_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("last_fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fetch_count", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint("fetch_count >= 0", name="ck_calendar_feeds_fetch_count"),
    )
    op.create_index("ix_calendar_feeds_organization_id", "calendar_feeds", ["organization_id"])
    op.create_index(
        "uq_calendar_feeds_active_per_user",
        "calendar_feeds",
        ["organization_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    apply_standard_tenant_rls("calendar_feeds")
    op.execute(f"GRANT SELECT, INSERT ON calendar_feeds TO {APP_ROLE}")
    op.execute(
        "GRANT UPDATE (revoked_at, revoked_by_user_id, last_fetched_at, fetch_count) "
        f"ON calendar_feeds TO {APP_ROLE}"
    )
    op.execute(f"REVOKE DELETE ON calendar_feeds FROM {APP_ROLE}")

    op.create_table(
        "calendar_feed_tokens",
        sa.Column("token_sha256", sa.String(64), primary_key=True),
        sa.Column(
            "feed_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("calendar_feeds.id", ondelete="RESTRICT"),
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
    op.execute(f"REVOKE ALL ON calendar_feed_tokens FROM {APP_ROLE}")
    op.execute(f"GRANT INSERT ON calendar_feed_tokens TO {APP_ROLE}")
    op.execute(
        """
        CREATE FUNCTION resolve_calendar_feed(p_token_sha256 text)
        RETURNS TABLE (feed_id uuid, organization_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT t.feed_id, t.organization_id
            FROM calendar_feed_tokens t
            WHERE t.token_sha256 = p_token_sha256
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION resolve_calendar_feed(text) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION resolve_calendar_feed(text) TO {APP_ROLE}")


def downgrade() -> None:
    op.execute("DROP FUNCTION resolve_calendar_feed(text)")
    op.drop_table("calendar_feed_tokens")
    op.drop_table("calendar_feeds")
