import os
import re
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.engine import make_url

from fastlang.core.config import Settings
from fastlang.core.db import Base
from fastlang.integrations.llm.fake import FakeLlm
from fastlang.main import create_app
from tests.integration.auth.fake_google import CLIENT_ID

DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+asyncpg://fastlang:fastlang@localhost:5433/fastlang_test"
)
REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")
FRONTEND = "https://app.example.com"
API = "https://api.example.com"


@pytest.fixture(scope="session")
def schema() -> None:
    name = make_url(DATABASE_URL).database or ""
    assert name.endswith("_test"), "Tests empty every table, so the database must end in _test"
    config = Config(Path(__file__).parents[2] / "alembic.ini")
    config.attributes["database_url"] = DATABASE_URL
    command.upgrade(config, "head")
    command.check(config)  # the migration and the models must agree


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="production",
        database_url=DATABASE_URL,
        redis_url=REDIS_URL,
        redis_prefix=f"test-{uuid.uuid4()}",  # fresh counters, without flushing Redis
        jwt_secret="test-secret-" + "x" * 32,
        frontend_url=FRONTEND,
        api_url=API,
        google_client_id=CLIENT_ID,
        google_client_secret="google-secret",
        smtp_host="unused.example.com",
        anthropic_api_key="unused",
    )


class FakeMailer:
    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    async def send_password_reset(self, to: str, link: str) -> None:
        self.sent.append((to, link))

    def last_token(self) -> str:
        match = re.search(r"#token=(.+)$", self.sent[-1][1])
        assert match
        return match[1]


@pytest.fixture
async def app(schema, settings):
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with app.state.sessionmaker() as db:
            tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
            await db.execute(text(f"TRUNCATE {tables}"))
            await db.commit()
        app.state.mailer = FakeMailer()
        app.state.llm = FakeLlm(delay=0)  # no test may reach a real provider
        yield app
    redis = Redis.from_url(REDIS_URL)
    keys = [key async for key in redis.scan_iter(f"{settings.redis_prefix}:*")]
    if keys:
        await redis.delete(*keys)
    await redis.aclose()


@pytest.fixture
async def sql(app):
    async def run(statement: str, **params):
        async with app.state.sessionmaker() as db:
            result = await db.execute(text(statement), params)
            await db.commit()
            return result.all() if result.returns_rows else None

    return run
