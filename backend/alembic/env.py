import asyncio
import sys
from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import pool

# This directory is named "alembic" (the script_location), which shadows the
# installed alembic library for any plain `import alembic.X`. Version scripts
# import rls_helpers as a bare top-level module instead - see its own file.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.config.settings import get_settings
from app.shared import model_registry  # noqa: F401
from app.shared.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Migrations always run with the elevated "owner" role (e.g. Supabase's
# postgres role, or the docker-compose bootstrap user locally), never the
# least-privilege app_user (ARCHITECTURE.md §13) - app_user cannot CREATE
# ROLE / GRANT / ALTER TABLE.
config.set_main_option("sqlalchemy.url", get_settings().migrations_database_url)


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
