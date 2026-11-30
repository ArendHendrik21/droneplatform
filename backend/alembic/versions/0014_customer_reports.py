"""customer_reports: frozen, versioned customer reports per job

PROJECT_SPEC.md §15; ARCHITECTURE.md §23; docs/adr/0007-customer-report.md.

One row per report version of a job. The row is created when the operator
asks for a report; a ProcessingRun (task_type "report_generate") then fills
in the frozen snapshot and the PDF. Once a version is ready it is never
changed: a correction is a new version.

The application role may SELECT, INSERT and UPDATE (the worker writes the
snapshot and the PDF reference after the INSERT), never DELETE: a report
that was generated is part of the job's history. A trigger refuses any
UPDATE of a row that already has a snapshot, so a ready report cannot be
rewritten in place, whatever the API does.

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from rls_helpers import APP_ROLE, apply_standard_tenant_rls
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE TYPE customer_report_status AS ENUM ('generating', 'ready', 'failed')")

    op.create_table(
        "customer_reports",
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
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(
                "generating", "ready", "failed", name="customer_report_status", create_type=False
            ),
            nullable=False,
            server_default="generating",
        ),
        # Operator choices made when the report was requested (PROJECT_SPEC.md
        # §15, §23): sections left out, each with an optional reason, and an
        # optional remark shown in the report as the operator's own words.
        sa.Column("excluded_sections", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("operator_note", sa.Text(), nullable=True),
        sa.Column("snapshot", postgresql.JSONB(), nullable=True),
        sa.Column("snapshot_schema_version", sa.Integer(), nullable=True),
        sa.Column("pdf_storage_key", sa.String(500), nullable=True),
        sa.Column("pdf_sha256", sa.String(64), nullable=True),
        sa.Column("pdf_size_bytes", sa.Integer(), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", postgresql.JSONB(), nullable=True),
        sa.Column(
            "processing_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("processing_runs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.UniqueConstraint("job_id", "version", name="uq_customer_reports_job_version"),
        sa.CheckConstraint("version >= 1", name="ck_customer_reports_version"),
        # A ready report always has its frozen content and its PDF.
        sa.CheckConstraint(
            "status <> 'ready' OR (snapshot IS NOT NULL AND pdf_storage_key IS NOT NULL "
            "AND pdf_sha256 IS NOT NULL AND generated_at IS NOT NULL)",
            name="ck_customer_reports_ready_complete",
        ),
    )
    op.create_index("ix_customer_reports_organization_id", "customer_reports", ["organization_id"])
    op.create_index("ix_customer_reports_job_id", "customer_reports", ["job_id"])
    apply_standard_tenant_rls("customer_reports")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON customer_reports TO {APP_ROLE}")
    op.execute(f"REVOKE DELETE ON customer_reports FROM {APP_ROLE}")

    op.execute(
        """
        CREATE FUNCTION customer_reports_refuse_rewrite() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.snapshot IS NOT NULL THEN
                RAISE EXCEPTION 'customer report % version % is frozen; create a new version',
                    OLD.job_id, OLD.version
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
            RETURN NEW;
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER customer_reports_frozen BEFORE UPDATE ON customer_reports "
        "FOR EACH ROW EXECUTE FUNCTION customer_reports_refuse_rewrite()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER customer_reports_frozen ON customer_reports")
    op.execute("DROP FUNCTION customer_reports_refuse_rewrite()")
    op.drop_table("customer_reports")
    op.execute("DROP TYPE customer_report_status")
