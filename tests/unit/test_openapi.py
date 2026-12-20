from fastlang.core.config import Settings
from fastlang.main import create_app


def test_schema_can_be_generated():
    """The web app's API types are generated from it."""
    settings = Settings(
        _env_file=None, database_url="unused", redis_url="unused", jwt_secret="x" * 32
    )
    assert (
        "/api/chat/conversations/{conversation_id}/messages"
        in (create_app(settings).openapi()["paths"])
    )
