import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

# Import every module that has tables, or Alembic will think they were dropped.
import fastlang.modules.auth.models
import fastlang.modules.chat.models  # noqa: F401
from fastlang.core.db import Base


def database_url() -> str:
    url = context.config.attributes.get("database_url")
    if url is None:
        from fastlang.core.config import get_settings

        url = get_settings().database_url
    return url


def migrate(connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def run() -> None:
    engine = create_async_engine(database_url())
    async with engine.connect() as connection:
        await connection.run_sync(migrate)
    await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline mode is not supported.")
asyncio.run(run())
