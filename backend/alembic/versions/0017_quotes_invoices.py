"""quotes, invoices, billing details, quote opt-out, document numbering

PROJECT_SPEC.md §8, §17, §18, §23; docs/adr/0010-quotes-invoices.md.

1. Billing details on the organization (the sender on a quote or invoice)
   and the customer (the addressee). Column-level UPDATE grants on
   organizations, as for time_zone (alembic 0011).
2. `jobs.quote_skipped_at` / `quote_skip_reason`: a job without a quote is
   an explicit choice, recorded, never assumed (PROJECT_SPEC.md §8, §23).
3. `document_counters`: per organization, kind and year, the last number
   issued. Invoice numbers must be consecutive without gaps; a number is
   taken only when an invoice is issued, under a row lock.
4. `quotes` and `invoices`: one row per document, lines as a validated JSON
   array, totals in euro cents. Once a quote is sent or an invoice issued,
   its number, parties, lines and totals are frozen by a trigger; only the
   status (and the PDF reference) may still change. No DELETE grant: a
   draft that is not wanted is cancelled.

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from rls_helpers import APP_ROLE, apply_standard_tenant_rls
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ORG_BILLING = (
    ("legal_name", sa.String(200)),
    ("address_line", sa.String(300)),
    ("postal_code", sa.String(20)),
    ("city", sa.String(100)),
    ("country_code", sa.String(2)),
    ("kvk_number", sa.String(20)),
    ("vat_number", sa.String(20)),
    ("iban", sa.String(34)),
)

_CUSTOMER_BILLING = (
    ("billing_address_line", sa.String(300)),
    ("billing_postal_code", sa.String(20)),
    ("billing_city", sa.String(100)),
    ("billing_country_code", sa.String(2)),
    ("vat_number", sa.String(20)),
)

# Columns a sent quote / issued invoice may still change.
_FROZEN_CHECK = """
CREATE FUNCTION {table}_refuse_rewrite() RETURNS trigger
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
        OR NEW.status = 'draft'
    ) THEN
        RAISE EXCEPTION '{label} % is frozen once sent; make a new one', OLD.number
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END;
$$
"""


def _document_table(name: str, status_type: str, extra: list[sa.Column]) -> None:
    op.create_table(
        name,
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
            "status",
            postgresql.ENUM(name=status_type, create_type=False),
            nullable=False,
            server_default="draft",
        ),
        sa.Column("number", sa.String(30), nullable=True),
        sa.Column("issue_date", sa.Date(), nullable=True),
        sa.Column("currency", sa.String(3), nullable=False, server_default="EUR"),
        # [{description, unit, quantity, unit_price_cents, vat_rate}] - see
        # app/commercial/lines.py; area quantities in m2 (SI), priced per ha.
        sa.Column("lines", postgresql.JSONB(), nullable=False, server_default="[]"),
        # Sender and addressee as they were when sent/issued.
        sa.Column("parties", postgresql.JSONB(), nullable=True),
        sa.Column("subtotal_cents", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("vat_cents", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("total_cents", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("pdf_storage_key", sa.String(500), nullable=True),
        sa.Column("pdf_sha256", sa.String(64), nullable=True),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        *extra,
        sa.UniqueConstraint("organization_id", "number", name=f"uq_{name}_number"),
        # A cancelled draft never got a number; anything that left the
        # operator did.
        sa.CheckConstraint(
            "status IN ('draft', 'cancelled') OR (number IS NOT NULL AND issue_date IS NOT NULL "
            "AND parties IS NOT NULL)",
            name=f"ck_{name}_numbered_when_sent",
        ),
    )
    op.create_index(f"ix_{name}_organization_id", name, ["organization_id"])
    op.create_index(f"ix_{name}_job_id", name, ["job_id"])
    apply_standard_tenant_rls(name)
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON {name} TO {APP_ROLE}")
    op.execute(f"REVOKE DELETE ON {name} FROM {APP_ROLE}")
    label = "quote" if name == "quotes" else "invoice"
    op.execute(_FROZEN_CHECK.format(table=name, label=label))
    op.execute(
        f"CREATE TRIGGER {name}_frozen BEFORE UPDATE ON {name} "
        f"FOR EACH ROW EXECUTE FUNCTION {name}_refuse_rewrite()"
    )


def upgrade() -> None:
    for column, kind in _ORG_BILLING:
        op.add_column("organizations", sa.Column(column, kind, nullable=True))
    op.add_column(
        "organizations",
        sa.Column("payment_term_days", sa.Integer(), nullable=False, server_default="14"),
    )
    columns = ", ".join([c for c, _ in _ORG_BILLING] + ["payment_term_days"])
    op.execute(f"GRANT UPDATE ({columns}) ON organizations TO {APP_ROLE}")

    for column, kind in _CUSTOMER_BILLING:
        op.add_column("customers", sa.Column(column, kind, nullable=True))

    op.add_column("jobs", sa.Column("quote_skipped_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("jobs", sa.Column("quote_skip_reason", sa.Text(), nullable=True))
    op.create_check_constraint(
        "ck_jobs_quote_skip_reason",
        "jobs",
        "(quote_skipped_at IS NULL) = (quote_skip_reason IS NULL)",
    )

    op.execute("CREATE TYPE commercial_document_kind AS ENUM ('quote', 'invoice')")
    op.create_table(
        "document_counters",
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column(
            "kind",
            postgresql.ENUM("quote", "invoice", name="commercial_document_kind", create_type=False),
            primary_key=True,
        ),
        sa.Column("year", sa.Integer(), primary_key=True),
        sa.Column("last_number", sa.Integer(), nullable=False),
        sa.CheckConstraint("last_number >= 1", name="ck_document_counters_positive"),
    )
    apply_standard_tenant_rls("document_counters")
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON document_counters TO {APP_ROLE}")

    op.execute("CREATE TYPE quote_status AS ENUM ('draft', 'sent', 'accepted', 'declined', 'cancelled')")
    op.execute("CREATE TYPE invoice_status AS ENUM ('draft', 'issued', 'paid', 'cancelled')")
    _document_table(
        "quotes",
        "quote_status",
        [
            sa.Column("valid_until", sa.Date(), nullable=True),
            sa.Column("terms", sa.Text(), nullable=True),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        ],
    )
    _document_table(
        "invoices",
        "invoice_status",
        [
            sa.Column("due_date", sa.Date(), nullable=True),
            sa.Column(
                "quote_id",
                postgresql.UUID(as_uuid=True),
                sa.ForeignKey("quotes.id", ondelete="RESTRICT"),
                nullable=True,
            ),
            # Where the area on the invoice came from: the quote, the
            # executed coverage, or typed by the operator (PROJECT_SPEC.md
            # §17: which one is right is not validated yet).
            sa.Column("area_basis", sa.String(20), nullable=True),
            sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        ],
    )


def downgrade() -> None:
    for name in ("invoices", "quotes"):
        op.execute(f"DROP TRIGGER {name}_frozen ON {name}")
        op.execute(f"DROP FUNCTION {name}_refuse_rewrite()")
        op.drop_table(name)
    op.execute("DROP TYPE invoice_status")
    op.execute("DROP TYPE quote_status")
    op.drop_table("document_counters")
    op.execute("DROP TYPE commercial_document_kind")
    op.drop_constraint("ck_jobs_quote_skip_reason", "jobs", type_="check")
    op.drop_column("jobs", "quote_skip_reason")
    op.drop_column("jobs", "quote_skipped_at")
    for column, _ in _CUSTOMER_BILLING:
        op.drop_column("customers", column)
    columns = ", ".join([c for c, _ in _ORG_BILLING] + ["payment_term_days"])
    op.execute(f"REVOKE UPDATE ({columns}) ON organizations FROM {APP_ROLE}")
    op.drop_column("organizations", "payment_term_days")
    for column, _ in _ORG_BILLING:
        op.drop_column("organizations", column)
