"""extensions and least-privilege app_user role

Revision ID: 0001
Revises:
Create Date: 2026-08-25
"""

import os
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    app_env = os.environ.get("APP_ENV", "development")
    password = os.environ.get("APP_DB_PASSWORD")
    if not password:
        if app_env == "production":
            raise RuntimeError(
                "APP_DB_PASSWORD must be set in the environment when APP_ENV=production "
                "(SECURITY.md §7: never hard-code production credentials)."
            )
        password = "app_user_dev_password"  # nosec: local development only

    escaped_password = password.replace("'", "''")

    # Least-privilege application role (ARCHITECTURE.md §13): not the Supabase
    # service_role, not a superuser, explicitly NOBYPASSRLS so forced RLS
    # policies actually apply to it.
    op.execute(
        "DO $$ BEGIN "
        "IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'app_user') THEN "
        "CREATE ROLE app_user WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS; "
        "END IF; "
        "END $$;"
    )
    op.execute(f"ALTER ROLE app_user WITH PASSWORD '{escaped_password}'")

    bind = op.get_bind()
    db_name = bind.execute(sa.text("SELECT current_database()")).scalar()
    op.execute(f"GRANT CONNECT ON DATABASE {db_name} TO app_user")
    op.execute("GRANT USAGE ON SCHEMA public TO app_user")


def downgrade() -> None:
    op.execute("REVOKE ALL PRIVILEGES ON SCHEMA public FROM app_user")
    op.execute("DROP ROLE IF EXISTS app_user")
    op.execute("DROP EXTENSION IF EXISTS postgis")
