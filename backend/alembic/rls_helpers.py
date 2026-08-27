"""Shared RLS/grant SQL for migrations (ARCHITECTURE.md §13). table_name is
always a hardcoded string literal from our own migration code, never
user/request input, so f-string SQL assembly here does not create an
injection risk (SECURITY.md §11 concerns user-controlled input).
"""

from alembic import op

APP_ROLE = "app_user"

TENANT_ID_EXPR = "organization_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid"


def apply_standard_tenant_rls(table_name: str) -> None:
    """Forced RLS with a fail-closed predicate: an unset app.current_org_id
    yields zero rows, never all rows (ARCHITECTURE.md §13).
    """
    op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_isolation_select ON {table_name} "
        f"FOR SELECT USING ({TENANT_ID_EXPR})"
    )
    op.execute(
        f"CREATE POLICY tenant_isolation_insert ON {table_name} "
        f"FOR INSERT WITH CHECK ({TENANT_ID_EXPR})"
    )
    op.execute(
        f"CREATE POLICY tenant_isolation_update ON {table_name} "
        f"FOR UPDATE USING ({TENANT_ID_EXPR}) WITH CHECK ({TENANT_ID_EXPR})"
    )
    op.execute(
        f"CREATE POLICY tenant_isolation_delete ON {table_name} "
        f"FOR DELETE USING ({TENANT_ID_EXPR})"
    )


def grant_standard_crud(table_name: str, role: str = APP_ROLE) -> None:
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table_name} TO {role}")


def grant_append_only(table_name: str, role: str = APP_ROLE) -> None:
    """SECURITY.md §14 / ARCHITECTURE.md §21: the application role may INSERT
    and SELECT audit rows, never UPDATE or DELETE them.
    """
    op.execute(f"GRANT SELECT, INSERT ON {table_name} TO {role}")
    op.execute(f"REVOKE UPDATE, DELETE ON {table_name} FROM {role}")
