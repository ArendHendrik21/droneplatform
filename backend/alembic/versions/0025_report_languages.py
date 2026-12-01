"""Report language: per customer report version, and a customer's default

docs/adr/0020-report-languages.md.

- `customer_reports.language`: the language the version was written in.
  Existing versions were Dutch. Covered by the existing freeze trigger:
  once a version has its snapshot it cannot change.
- `customers.report_language`: the language new reports for this customer
  start in; null means the organization default (Dutch).

Revision ID: 0025
Revises: 0024
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LANGUAGES = "('nl', 'en', 'it', 'de')"


def upgrade() -> None:
    op.add_column(
        "customer_reports", sa.Column("language", sa.String(2), nullable=False, server_default="nl")
    )
    op.create_check_constraint(
        "ck_customer_reports_language", "customer_reports", f"language IN {_LANGUAGES}"
    )
    op.add_column("customers", sa.Column("report_language", sa.String(2), nullable=True))
    op.create_check_constraint(
        "ck_customers_report_language",
        "customers",
        f"report_language IS NULL OR report_language IN {_LANGUAGES}",
    )


def downgrade() -> None:
    op.drop_constraint("ck_customers_report_language", "customers")
    op.drop_column("customers", "report_language")
    op.drop_constraint("ck_customer_reports_language", "customer_reports")
    op.drop_column("customer_reports", "language")
