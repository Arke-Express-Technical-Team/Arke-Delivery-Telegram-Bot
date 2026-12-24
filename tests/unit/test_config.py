"""Tests for safe application configuration validation."""
import pytest
from pydantic import SecretStr, ValidationError

from core.config import Settings


def test_settings_normalize_valid_log_level() -> None:
    settings = Settings(bot_token=SecretStr("test-token"), log_level="debug")

    assert settings.log_level == "DEBUG"


def test_settings_reject_empty_bot_token() -> None:
    with pytest.raises(ValidationError):
        Settings(bot_token=SecretStr("   "))


def test_settings_reject_unknown_log_level() -> None:
    with pytest.raises(ValidationError):
        Settings(bot_token=SecretStr("test-token"), log_level="VERBOSE")


def test_settings_use_the_configured_owner_telegram_username_by_default() -> None:
    settings = Settings(bot_token=SecretStr("test-token"))

    assert settings.owner_telegram_username == "tr_ea_su_re"


def test_settings_normalize_owner_telegram_username() -> None:
    settings = Settings(
        bot_token=SecretStr("test-token"),
        owner_telegram_username="@tr_ea_su_re",
    )

    assert settings.owner_telegram_username == "tr_ea_su_re"


@pytest.mark.parametrize("username", ["", "owner name", "owner-name", "owner.name"])
def test_settings_reject_invalid_owner_telegram_username(username: str) -> None:
    with pytest.raises(ValidationError):
        Settings(
            bot_token=SecretStr("test-token"),
            owner_telegram_username=username,
        )


def test_settings_default_http_server_values() -> None:
    settings = Settings(bot_token=SecretStr("test-token"))

    assert settings.http_host == "0.0.0.0"
    assert settings.port == 8080


@pytest.mark.parametrize("port", [0, -1, 65536])
def test_settings_reject_invalid_http_port(port: int) -> None:
    with pytest.raises(ValidationError):
        Settings(bot_token=SecretStr("test-token"), port=port)
