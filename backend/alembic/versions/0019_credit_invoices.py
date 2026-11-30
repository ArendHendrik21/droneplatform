"""credit invoices: an issued invoice is corrected by a credit invoice that
refers to it

PROJECT_SPEC.md §17; docs/adr/0010-quotes-invoices.md (addendum).

A credit invoice is a row in `invoices` with `credits_invoice_id` set. It
has the same numbering (one consecutive F- series), is issued and frozen the
same way, and its totals are stored negative so sums over a job's invoices
are the net invoiced amount. The reference to the credited invoice is frozen
with the rest once issued.

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _frozen_function(extra: str) -> str:
    return f"""
CREATE OR REPLACE FUNCTION invoices_refuse_rewrite() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status <> 'draft' AND (
        NEW.number IS DISTINCT FROM OLD.number
        OR NEW.lines IS DISTINCT FROM OLD.lines
        OR NEW.parties IS DISTINCT FROM OLD.parties
        OR NEW.subtotal_cents IS DISTINCT FROM OLD.subtotal_cents
        OR NEW.vat_cents IS DISTINCT FROM OLD.vat_cents
        OR NEW.total_cents IS DISTINCT FROM OLD.total_cents
        OR NEW.issue_date IS DISTINCT FROM OLD.issue_date
        OR NEW.job_id IS DISTINCT FROM OLD.job_id
        {extra}
        OR NEW.status = 'draft'
    ) THEN
        RAISE EXCEPTION 'invoice % is frozen once sent; make a new one', OLD.number
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END;
$$
"""


def upgrade() -> None:
    op.add_column(
        "invoices",
        sa.Column(
            "credits_invoice_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("invoices.id", ondelete="RESTRICT"),
            nullable=True,
        ),
    )
    op.create_index("ix_invoices_credits_invoice_id", "invoices", ["credits_invoice_id"])
    op.create_check_constraint(
        "ck_invoices_credit_not_self", "invoices", "credits_invoice_id IS NULL OR credits_invoice_id <> id"
    )
    # A credit invoice never adds to what is owed; an ordinary one never
    # subtracts. NOT VALID: checked for every new or changed row, not for
    # rows a development downgrade left behind (see downgrade()).
    op.execute(
        "ALTER TABLE invoices ADD CONSTRAINT ck_invoices_credit_sign CHECK ("
        "(credits_invoice_id IS NULL AND total_cents >= 0) "
        "OR (credits_invoice_id IS NOT NULL AND total_cents <= 0)) NOT VALID"
    )
    op.execute(_frozen_function("OR NEW.credits_invoice_id IS DISTINCT FROM OLD.credits_invoice_id"))


def downgrade() -> None:
    """Development only, like the other downgrades: credit invoices lose the
    reference to the invoice they correct and keep their negative totals."""
    op.execute(_frozen_function(""))
    op.drop_constraint("ck_invoices_credit_sign", "invoices", type_="check")
    op.drop_constraint("ck_invoices_credit_not_self", "invoices", type_="check")
    op.drop_index("ix_invoices_credits_invoice_id", table_name="invoices")
    op.drop_column("invoices", "credits_invoice_id")
