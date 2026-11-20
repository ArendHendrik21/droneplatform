"""application_records (EU 2023/564) + provenance for them

PROJECT_SPEC.md §13a; docs/adr/0005-application-record.md. This migration:

1. Creates `application_records`: one row per use of one plant protection
   product within a Job, with the Annex A fields of Implementing Regulation
   (EU) 2023/564 plus applicator, equipment and quantity applied. Standard
   tenant RLS and CRUD grants - records are voided, never deleted, but that
   is enforced by the API surface (there is no DELETE endpoint), the same
   way Customers/Properties/Jobs rely on the API for their lifecycle.
2. Extends the canonical provenance table rather than adding a second one
   (ARCHITECTURE.md §14): `flight_value_provenance.flight_id` becomes
   nullable, a nullable `application_record_id` is added, and a CHECK
   constraint requires exactly one of the two. Every existing row has
   flight_id set, so the constraint holds for existing data without a
   backfill.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from rls_helpers import apply_standard_tenant_rls, grant_standard_crud
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "CREATE TYPE application_type_of_use AS ENUM ('surface_area', 'closed_space', 'seed_treatment')"
    )
    op.execute("CREATE TYPE application_dose_unit AS ENUM ('L/ha', 'kg/ha')")
    op.execute("CREATE TYPE application_quantity_unit AS ENUM ('L', 'kg')")

    op.create_table(
        "application_records",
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
        sa.Column(
            "type_of_use",
            postgresql.ENUM(
                "surface_area", "closed_space", "seed_treatment",
                name="application_type_of_use", create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("product_name", sa.String(200), nullable=True),
        sa.Column("authorisation_number", sa.String(50), nullable=True),
        sa.Column("application_date", sa.Date(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dose_value", sa.Numeric(12, 4), nullable=True),
        sa.Column(
            "dose_unit",
            postgresql.ENUM("L/ha", "kg/ha", name="application_dose_unit", create_type=False),
            nullable=True,
        ),
        sa.Column("parcel_reference", sa.String(200), nullable=True),
        sa.Column("area_treated_m2", sa.Numeric(14, 3), nullable=True),
        sa.Column("crop_name", sa.String(200), nullable=True),
        sa.Column("crop_eppo_code", sa.String(10), nullable=True),
        sa.Column("growth_stage_bbch", sa.String(20), nullable=True),
        sa.Column("applicator_name", sa.String(200), nullable=True),
        sa.Column("equipment", sa.String(300), nullable=True),
        sa.Column("quantity_applied_value", sa.Numeric(14, 3), nullable=True),
        sa.Column(
            "quantity_applied_unit",
            postgresql.ENUM("L", "kg", name="application_quantity_unit", create_type=False),
            nullable=True,
        ),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("voided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "voided_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("void_reason", sa.Text(), nullable=True),
        # A non-negative area/dose/quantity is a data-integrity rule, not a
        # legal judgement - enforced here as well as in the API schemas.
        sa.CheckConstraint("area_treated_m2 IS NULL OR area_treated_m2 >= 0", name="ck_application_area"),
        sa.CheckConstraint("dose_value IS NULL OR dose_value >= 0", name="ck_application_dose"),
        sa.CheckConstraint(
            "quantity_applied_value IS NULL OR quantity_applied_value >= 0", name="ck_application_quantity"
        ),
        # A voided record always says why and when.
        sa.CheckConstraint(
            "(voided_at IS NULL AND void_reason IS NULL) "
            "OR (voided_at IS NOT NULL AND void_reason IS NOT NULL)",
            name="ck_application_void_reason",
        ),
    )
    op.create_index("ix_application_records_organization_id", "application_records", ["organization_id"])
    op.create_index("ix_application_records_job_id", "application_records", ["job_id"])
    apply_standard_tenant_rls("application_records")
    grant_standard_crud("application_records")

    # --- canonical provenance: one table, two possible parents ---
    op.alter_column("flight_value_provenance", "flight_id", nullable=True)
    op.add_column(
        "flight_value_provenance",
        sa.Column(
            "application_record_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("application_records.id", ondelete="CASCADE"),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_flight_value_provenance_application_record_id",
        "flight_value_provenance",
        ["application_record_id"],
    )
    op.create_check_constraint(
        "ck_flight_value_provenance_one_parent",
        "flight_value_provenance",
        "num_nonnulls(flight_id, application_record_id) = 1",
    )


def downgrade() -> None:
    op.drop_constraint("ck_flight_value_provenance_one_parent", "flight_value_provenance", type_="check")
    op.execute("DELETE FROM flight_value_provenance WHERE application_record_id IS NOT NULL")
    op.drop_index("ix_flight_value_provenance_application_record_id", "flight_value_provenance")
    op.drop_column("flight_value_provenance", "application_record_id")
    op.alter_column("flight_value_provenance", "flight_id", nullable=False)

    op.drop_table("application_records")
    op.execute("DROP TYPE application_quantity_unit")
    op.execute("DROP TYPE application_dose_unit")
    op.execute("DROP TYPE application_type_of_use")
