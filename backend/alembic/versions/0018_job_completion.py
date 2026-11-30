"""job completion: an explicit, recorded completion with the open points the
operator accepted

PROJECT_SPEC.md §18, §23; docs/adr/0011-job-completion.md.

One row per completion. Completing a job records who, when, an optional note
and the open points the operator saw and accepted at that moment; reopening
fills the reopened_* columns of that row once. A job's history of completions
is never rewritten: the application role may SELECT and INSERT, may UPDATE
only the reopened_* columns, and never DELETE. A trigger refuses a second
reopen of the same row. At most one completion per job is current (not
reopened) at a time.

jobs.status stays the quick filter; it is kept in step by the API in the
same transaction as the completion row.

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from rls_helpers import APP_ROLE, apply_standard_tenant_rls
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "job_completions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "completed_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("note", sa.Text(), nullable=True),
        # [{"code", "text"}] - what was still open and accepted when completing.
        sa.Column("open_items", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("reopened_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "reopened_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("reopen_reason", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "(reopened_at IS NULL) = (reopen_reason IS NULL)",
            name="ck_job_completions_reopen_has_reason",
        ),
    )
    op.create_index(
        "uq_job_completions_current",
        "job_completions",
        ["job_id"],
        unique=True,
        postgresql_where=sa.text("reopened_at IS NULL"),
    )
    op.execute(
        """
        CREATE FUNCTION job_completions_refuse_rewrite() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.reopened_at IS NOT NULL THEN
                RAISE EXCEPTION 'job completion % was already reopened', OLD.id
                    USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER job_completions_refuse_rewrite BEFORE UPDATE ON job_completions "
        "FOR EACH ROW EXECUTE FUNCTION job_completions_refuse_rewrite()"
    )
    apply_standard_tenant_rls("job_completions")
    op.execute(f"GRANT SELECT, INSERT ON job_completions TO {APP_ROLE}")
    op.execute(
        f"GRANT UPDATE (reopened_at, reopened_by_user_id, reopen_reason, updated_at) "
        f"ON job_completions TO {APP_ROLE}"
    )


def downgrade() -> None:
    op.drop_table("job_completions")
    op.execute("DROP FUNCTION IF EXISTS job_completions_refuse_rewrite()")
