"""Typed settings from environment variables and local .env."""
import logging
import re
from urllib.parse import urlsplit

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    bot_token: SecretStr
    log_level: str = "INFO"
    owner_telegram_username: str = "tr_ea_su_re"
    admin_telegram_user_ids: str = ""
    courier_telegram_user_ids: str = ""
    supabase_url: str | None = None
    supabase_service_role_key: SecretStr | None = None
    paystack_secret_key: SecretStr | None = None
    paystack_webhook_secret: SecretStr | None = None
    telegram_webhook_url: str | None = None
    telegram_webhook_secret: SecretStr | None = None
    http_host: str = "0.0.0.0"
    port: int = 8080
    customer_confirmation_reminder_hours: int = 24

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

    @field_validator("admin_telegram_user_ids")
    @classmethod
    def validate_admin_telegram_user_ids(cls, value: str) -> str:
        """Validate a comma-separated allowlist of positive Telegram user IDs."""
        normalized = value.strip()
        if not normalized:
            return ""

        user_ids = [user_id.strip() for user_id in normalized.split(",")]
        if any(
            not re.fullmatch(r"[0-9]+", user_id) or int(user_id) <= 0
            for user_id in user_ids
        ):
            raise ValueError(
                "ADMIN_TELEGRAM_USER_IDS must be a comma-separated list of positive numeric IDs."
            )

        # Normalize IDs and remove duplicates while preserving configuration order.
        return ",".join(dict.fromkeys(str(int(user_id)) for user_id in user_ids))

    @property
    def authorized_admin_telegram_user_ids(self) -> frozenset[int]:
        """Return the configured admin allowlist as immutable numeric IDs."""
        return frozenset(
            int(user_id)
            for user_id in self.admin_telegram_user_ids.split(",")
            if user_id
        )

    @field_validator("courier_telegram_user_ids")
    @classmethod
    def validate_courier_telegram_user_ids(cls, value: str) -> str:
        """Validate a comma-separated allowlist of positive courier Telegram IDs."""
        normalized = value.strip()
        if not normalized:
            return ""
        user_ids = [user_id.strip() for user_id in normalized.split(",")]
        if any(
            not re.fullmatch(r"[0-9]+", user_id) or int(user_id) <= 0
            for user_id in user_ids
        ):
            raise ValueError(
                "COURIER_TELEGRAM_USER_IDS must be a comma-separated list of positive numeric IDs."
            )
        return ",".join(dict.fromkeys(str(int(user_id)) for user_id in user_ids))

    @property
    def authorized_courier_telegram_user_ids(self) -> frozenset[int]:
        """Return the configured courier allowlist as immutable numeric IDs."""
        return frozenset(
            int(user_id)
            for user_id in self.courier_telegram_user_ids.split(",")
            if user_id
        )

    @field_validator("supabase_url")
    @classmethod
    def validate_supabase_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().rstrip("/")
        if not normalized.startswith(("https://", "http://")):
            raise ValueError("SUPABASE_URL must be a valid HTTP(S) URL.")
        return normalized

    @field_validator("paystack_secret_key", "paystack_webhook_secret")
    @classmethod
    def validate_optional_secrets(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and not value.get_secret_value().strip():
            raise ValueError("Configured Paystack secrets must not be empty.")
        return value

    @field_validator("telegram_webhook_url")
    @classmethod
    def validate_telegram_webhook_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        parsed = urlsplit(normalized)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path != "/webhooks/telegram"
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                "TELEGRAM_WEBHOOK_URL must be an HTTPS URL ending in /webhooks/telegram."
            )
        try:
            _ = parsed.port
        except ValueError as exc:
            raise ValueError("TELEGRAM_WEBHOOK_URL contains an invalid port.") from exc
        return normalized.rstrip("/")

    @field_validator("telegram_webhook_secret")
    @classmethod
    def validate_telegram_webhook_secret(
        cls,
        value: SecretStr | None,
    ) -> SecretStr | None:
        if value is None:
            return None
        secret = value.get_secret_value().strip()
        if (
            len(secret) < 32
            or len(secret) > 256
            or not re.fullmatch(r"[A-Za-z0-9_-]+", secret)
        ):
            raise ValueError(
                "TELEGRAM_WEBHOOK_SECRET must contain 32–256 letters, numbers, "
                "underscores, or hyphens."
            )
        return SecretStr(secret)

    @field_validator("http_host")
    @classmethod
    def validate_http_host(cls, value: str) -> str:
        host = value.strip()
        if not host:
            raise ValueError("HTTP_HOST must not be empty.")
        return host

    @field_validator("port")
    @classmethod
    def validate_port(cls, value: int) -> int:
        if not 1 <= value <= 65535:
            raise ValueError("PORT must be between 1 and 65535.")
        return value

    @field_validator("customer_confirmation_reminder_hours")
    @classmethod
    def validate_customer_confirmation_reminder_hours(cls, value: int) -> int:
        if not 1 <= value <= 168:
            raise ValueError("CUSTOMER_CONFIRMATION_REMINDER_HOURS must be between 1 and 168.")
        return value


def get_settings() -> Settings:
    return Settings()
