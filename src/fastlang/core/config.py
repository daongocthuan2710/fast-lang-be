from datetime import timedelta
from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: Literal["development", "production"] = "development"
    database_url: str
    redis_url: str
    redis_prefix: str = "fastlang"
    jwt_secret: str = Field(min_length=32)

    frontend_url: str = "http://localhost:3000"
    api_url: str = "http://localhost:8000"

    google_client_id: str = ""
    google_client_secret: str = ""

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_starttls: bool = True
    smtp_username: str = ""
    smtp_password: str = ""
    mail_from: str = "Fast Lang <no-reply@example.com>"

    # Empty: the chatbot gives a fixed answer. See integrations/llm/fake.py.
    anthropic_api_key: str = ""
    llm_model: str = "claude-opus-5-5"  # add its price to integrations/llm/tokens.py
    llm_max_output_tokens: int = 4000  # the model's thinking counts too
    llm_timeout: timedelta = timedelta(seconds=90)  # for a whole answer

    chat_daily_messages: int = 30
    # What is sent back to the model: at most this many messages and, roughly, tokens.
    chat_history_messages: int = 30
    chat_history_tokens: int = 8000

    access_token_ttl: timedelta = timedelta(minutes=15)
    # A refresh token dies after this long unused...
    refresh_token_ttl: timedelta = timedelta(days=14)
    # ...and the whole session dies after this long, however active it is.
    session_ttl: timedelta = timedelta(days=90)
    # A token replayed this soon after rotation is treated as two tabs racing, not theft.
    refresh_reuse_grace: timedelta = timedelta(seconds=10)
    reset_token_ttl: timedelta = timedelta(minutes=30)
    reset_email_cooldown: timedelta = timedelta(seconds=60)

    login_window: timedelta = timedelta(minutes=15)
    login_max_per_email_and_ip: int = 5
    login_max_per_email: int = 20
    login_max_per_ip: int = 50

    @field_validator("frontend_url", "api_url")
    @classmethod
    def strip_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @model_validator(mode="after")
    def check_production(self) -> Self:
        if self.is_production:
            if not (
                self.frontend_url.startswith("https://") and self.api_url.startswith("https://")
            ):
                raise ValueError("FRONTEND_URL and API_URL must use https in production")
            if not self.smtp_host:
                raise ValueError("SMTP_HOST is required in production")
            if not self.anthropic_api_key:
                raise ValueError("ANTHROPIC_API_KEY is required in production")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def google_enabled(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret)

    @property
    def google_redirect_uri(self) -> str:
        return f"{self.api_url}/api/auth/google/callback"


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]  # the values come from env
