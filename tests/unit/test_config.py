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


def test_settings_have_no_admins_when_the_allowlist_is_empty() -> None:
    settings = Settings(bot_token=SecretStr("test-token"))

    assert settings.authorized_admin_telegram_user_ids == frozenset()


def test_settings_parse_multiple_admin_telegram_user_ids() -> None:
    settings = Settings(
        bot_token=SecretStr("test-token"),
        admin_telegram_user_ids="123456789, 987654321, 123456789",
    )

    assert settings.admin_telegram_user_ids == "123456789,987654321"
    assert settings.authorized_admin_telegram_user_ids == frozenset(
        {123456789, 987654321}
    )


@pytest.mark.parametrize(
    "admin_ids",
    [
        "123456789,not-a-number",
        "123456789,,987654321",
        "0",
        "-123456789",
        "123 456",
    ],
)
def test_settings_reject_invalid_admin_telegram_user_ids(admin_ids: str) -> None:
    with pytest.raises(ValidationError):
        Settings(
            bot_token=SecretStr("test-token"),
            admin_telegram_user_ids=admin_ids,
        )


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



def test_settings_accepts_https_telegram_webhook_url_and_secret() -> None:
    settings = Settings(
        bot_token=SecretStr("test-token"),
        telegram_webhook_url="https://bot.example.com/webhooks/telegram",
        telegram_webhook_secret=SecretStr("s" * 32),
    )

    assert settings.telegram_webhook_url == "https://bot.example.com/webhooks/telegram"
    assert settings.telegram_webhook_secret is not None
    assert settings.telegram_webhook_secret.get_secret_value() == "s" * 32


@pytest.mark.parametrize(
    "url",
    [
        "http://bot.example.com/webhooks/telegram",
        "https://bot.example.com/telegram",
        "https://bot.example.com/webhooks/telegram?token=value",
        "https://bot.example.com/webhooks/telegram#fragment",
        "https:///webhooks/telegram",
    ],
)
def test_settings_rejects_invalid_telegram_webhook_url(url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(bot_token=SecretStr("test-token"), telegram_webhook_url=url)


@pytest.mark.parametrize(
    "secret",
    [
        "",
        "short-secret",
        "contains spaces and punctuation !",
        "s" * 257,
    ],
)
def test_settings_rejects_invalid_telegram_webhook_secret(secret: str) -> None:
    with pytest.raises(ValidationError):
        Settings(
            bot_token=SecretStr("test-token"),
            telegram_webhook_secret=SecretStr(secret),
        )



def test_settings_have_no_couriers_when_the_allowlist_is_empty() -> None:
    settings = Settings(bot_token=SecretStr("test-token"))

    assert settings.authorized_courier_telegram_user_ids == frozenset()


def test_settings_parse_and_deduplicate_courier_telegram_user_ids() -> None:
    settings = Settings(
        bot_token=SecretStr("test-token"),
        courier_telegram_user_ids="555666777, 888999000, 555666777",
    )

    assert settings.courier_telegram_user_ids == "555666777,888999000"
    assert settings.authorized_courier_telegram_user_ids == frozenset(
        {555666777, 888999000}
    )


@pytest.mark.parametrize(
    "courier_ids",
    [
        "555666777,not-a-number",
        "555666777,,888999000",
        "0",
        "-555666777",
        "555 666 777",
    ],
)
def test_settings_reject_invalid_courier_telegram_user_ids(courier_ids: str) -> None:
    with pytest.raises(ValidationError):
        Settings(
            bot_token=SecretStr("test-token"),
            courier_telegram_user_ids=courier_ids,
        )
