"""Typed settings from environment variables and local .env."""
import logging
import re

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    bot_token: SecretStr
    log_level: str = "INFO"
    owner_telegram_username: str = "tr_ea_su_re"
    supabase_url: str | None = None
    supabase_service_role_key: SecretStr | None = None

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @field_validator("bot_token")
    @classmethod
    def validate_bot_token(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("BOT_TOKEN must not be empty.")
        return value

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        normalized = value.upper().strip()
        level = getattr(logging, normalized, None)
        if not isinstance(level, int):
            raise ValueError("LOG_LEVEL must be a valid Python logging level.")
        return normalized

    @field_validator("owner_telegram_username")
    @classmethod
    def validate_owner_telegram_username(cls, value: str) -> str:
        username = value.strip().removeprefix("@")
        if not re.fullmatch(r"[A-Za-z0-9_]+", username):
            raise ValueError(
                "OWNER_TELEGRAM_USERNAME must contain only letters, numbers, and underscores."
            )
        return username

    @field_validator("supabase_url")
    @classmethod
    def validate_supabase_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().rstrip("/")
        if not normalized.startswith(("https://", "http://")):
            raise ValueError("SUPABASE_URL must be a valid HTTP(S) URL.")
        return normalized


def get_settings() -> Settings:
    return Settings()
