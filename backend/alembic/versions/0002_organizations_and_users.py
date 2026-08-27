"""organizations, users, organization_members

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(200), nullable=False, unique=True),
    )
    # An organization is the tenant boundary itself, not an organization-owned
    # row - only its own id (the active organization) is visible, not the
    # standard tenant_isolation policy (ARCHITECTURE.md §13).
    op.execute("ALTER TABLE organizations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organizations FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY active_organization_only ON organizations "
        "FOR SELECT USING (id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)"
    )
    op.execute("GRANT SELECT ON organizations TO app_user")

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
    )
    # Self-scoped: a user always sees/creates only their own profile row,
    # resolved from the validated JWT sub, independent of organization context.
    op.execute("ALTER TABLE users ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE users FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY self_only_select ON users "
        "FOR SELECT USING (id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY self_only_insert ON users "
        "FOR INSERT WITH CHECK (id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY self_only_update ON users "
        "FOR UPDATE USING (id = NULLIF(current_setting('app.current_user_id', true), '')::uuid) "
        "WITH CHECK (id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON users TO app_user")

    op.execute(
        "CREATE TYPE organization_role AS ENUM "
        "('owner', 'administrator', 'operator', 'office_staff', 'read_only_customer')"
    )
    op.create_table(
        "organization_members",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "user_id", postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column(
            "role",
            postgresql.ENUM("owner", "administrator", "operator", "office_staff", "read_only_customer",
                             name="organization_role", create_type=False),
            nullable=False,
        ),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_organization_members_org_user"),
    )
    op.create_index("ix_organization_members_organization_id", "organization_members", ["organization_id"])
    op.create_index("ix_organization_members_user_id", "organization_members", ["user_id"])

    # A membership row must be visible either to the member themself (needed to
    # discover org memberships before an org is selected) or to anyone already
    # scoped to that organization (ARCHITECTURE.md §13).
    op.execute("ALTER TABLE organization_members ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organization_members FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY member_self_or_org ON organization_members "
        "FOR SELECT USING ("
        "  user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid"
        "  OR organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid"
        ")"
    )
    op.execute(
        "CREATE POLICY member_write_org_scoped ON organization_members "
        "FOR INSERT WITH CHECK "
        "(organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY member_update_org_scoped ON organization_members "
        "FOR UPDATE USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid) "
        "WITH CHECK (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)"
    )
    op.execute(
        "CREATE POLICY member_delete_org_scoped ON organization_members "
        "FOR DELETE USING (organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid)"
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON organization_members TO app_user")


def downgrade() -> None:
    op.drop_table("organization_members")
    op.execute("DROP TYPE organization_role")
    op.drop_table("users")
    op.drop_table("organizations")
