"""Per-organization time zone, and the zone each application record was made in

docs/BACKLOG.md ("Per-organization time zone"): Application record prefill
turned UTC flight starts into a local date and hour with a fixed
Europe/Amsterdam zone, wrong for an operator in Portugal or Greece. This
migration:

1. Adds `organizations.time_zone` (IANA name, default Europe/Amsterdam, so
   every existing organization keeps today's behaviour), and lets the
   active organization update that one column (plus updated_at) through
   RLS - the first UPDATE path on organizations for app_user.
2. Adds `application_records.time_zone`: the zone the record's local date
   and start hour were derived in. Stored per record so changing the
   organization's zone later never silently reinterprets an existing legal
   record. Existing rows were all made in Europe/Amsterdam.

The value is validated as an IANA zone name by the API (zoneinfo), not by
the database: PostgreSQL has no portable CHECK for that.

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-22
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DEFAULT_TIME_ZONE = "Europe/Amsterdam"


def upgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column("time_zone", sa.String(64), nullable=False, server_default=DEFAULT_TIME_ZONE),
    )
    op.execute(
        "CREATE POLICY active_organization_update ON organizations FOR UPDATE "
        "USING (id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) "
        "WITH CHECK (id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)"
    )
    op.execute("GRANT UPDATE (time_zone, updated_at) ON organizations TO app_user")

    op.add_column(
        "application_records",
        sa.Column("time_zone", sa.String(64), nullable=False, server_default=DEFAULT_TIME_ZONE),
    )


def downgrade() -> None:
    op.drop_column("application_records", "time_zone")
    op.execute("REVOKE UPDATE (time_zone, updated_at) ON organizations FROM app_user")
    op.execute("DROP POLICY IF EXISTS active_organization_update ON organizations")
    op.drop_column("organizations", "time_zone")
