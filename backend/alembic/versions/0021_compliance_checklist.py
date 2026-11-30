"""compliance checklist: where the work is, what kind of work, where the
operator is registered, and the operator's verifications

PROJECT_SPEC.md §6, §7, §23; docs/adr/0013-compliance-checklist.md.

- properties.location_code: ISO 3166-1/-2 code of where the land is
  ("IT", "IT-52", "IT-BZ"); the rules that apply follow from it.
- jobs.work_type: reconnaissance, spreading, spraying of plant protection
  products, other spraying.
- organizations.uas_registration_country: the country of UAS operator
  registration (Reg. 2019/947 art. 14).
- compliance_verifications: append-only. Each row is the operator's
  statement about one rule on one job at one moment: verified (with a
  document and/or a note), not applicable (with a reason), or reopened. The
  latest row per job and rule is the current state; nothing is updated or
  deleted. The rule's content hash is stored, so a verification against an
  older version of a rule is visible as such.

Revision ID: 0021
Revises: 0020
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from rls_helpers import APP_ROLE, apply_standard_tenant_rls
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("properties", sa.Column("location_code", sa.String(10), nullable=True))
    op.create_check_constraint(
        "ck_properties_location_code",
        "properties",
        "location_code IS NULL OR location_code ~ '^[A-Z]{2}(-[A-Z0-9]{1,3})?$'",
    )
    work_type = postgresql.ENUM(
        "reconnaissance",
        "spreading",
        "spraying_ppp",
        "spraying_other",
        name="job_work_type",
        create_type=False,
    )
    work_type.create(op.get_bind(), checkfirst=True)
    op.add_column("jobs", sa.Column("work_type", work_type, nullable=True))
    op.add_column("organizations", sa.Column("uas_registration_country", sa.String(2), nullable=True))
    op.execute(f"GRANT UPDATE (uas_registration_country) ON organizations TO {APP_ROLE}")

    outcome = postgresql.ENUM(
        "verified", "not_applicable", "reopened", name="compliance_outcome", create_type=False
    )
    outcome.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "compliance_verifications",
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
        sa.Column("rule_id", sa.String(80), nullable=False),
        sa.Column("rule_hash", sa.String(64), nullable=False),
        sa.Column("outcome", outcome, nullable=False),
        sa.Column(
            "document_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("documents.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "verified_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.CheckConstraint(
            "outcome <> 'not_applicable' OR note IS NOT NULL", name="ck_compliance_not_applicable_has_reason"
        ),
        sa.CheckConstraint(
            "outcome <> 'verified' OR note IS NOT NULL OR document_id IS NOT NULL",
            name="ck_compliance_verified_has_evidence",
        ),
    )
    op.create_index(
        "ix_compliance_verifications_job_rule",
        "compliance_verifications",
        ["job_id", "rule_id", "created_at"],
    )
    apply_standard_tenant_rls("compliance_verifications")
    op.execute(f"GRANT SELECT, INSERT ON compliance_verifications TO {APP_ROLE}")


def downgrade() -> None:
    op.drop_table("compliance_verifications")
    op.execute("DROP TYPE IF EXISTS compliance_outcome")
    op.drop_column("organizations", "uas_registration_country")
    op.drop_column("jobs", "work_type")
    op.execute("DROP TYPE IF EXISTS job_work_type")
    op.drop_constraint("ck_properties_location_code", "properties", type_="check")
    op.drop_column("properties", "location_code")
