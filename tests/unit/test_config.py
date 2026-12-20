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
