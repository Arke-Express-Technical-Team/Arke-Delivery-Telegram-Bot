"""Tests for the Telegram command menu and start command behavior."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import SecretStr

import main as application
from bot.commands import BOT_COMMANDS, START_COMMAND, register_bot_commands
from bot.handlers.start import start_handler
from bot.messages import WELCOME_MESSAGE


def test_command_registry_contains_only_the_supported_start_command() -> None:
    assert [(command.command, command.description) for command in BOT_COMMANDS] == [
        (START_COMMAND, "Start a delivery request."),
    ]


@pytest.mark.asyncio
async def test_register_bot_commands_publishes_the_central_command_list() -> None:
    bot = SimpleNamespace(set_my_commands=AsyncMock())

    await register_bot_commands(bot)  # type: ignore[arg-type]

    bot.set_my_commands.assert_awaited_once_with(list(BOT_COMMANDS))


@pytest.mark.asyncio
async def test_start_handler_replies_with_welcome_and_delivery_button() -> None:
    message = SimpleNamespace(answer=AsyncMock())

    await start_handler(message)  # type: ignore[arg-type]

    message.answer.assert_awaited_once()
    assert message.answer.await_args.args == (WELCOME_MESSAGE,)
    keyboard = message.answer.await_args.kwargs["reply_markup"]
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert len(buttons) == 1
    assert buttons[0].callback_data == "delivery:start"


@pytest.mark.asyncio
async def test_main_registers_commands_before_polling_and_closes_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    close_session = AsyncMock()
    bot = SimpleNamespace(session=SimpleNamespace(close=close_session))

    async def register_commands(_bot: object) -> None:
        events.append("register_commands")

    async def start_polling(*_args: object, **_kwargs: object) -> None:
        events.append("start_polling")

    dispatcher = SimpleNamespace(
        include_router=MagicMock(),
        start_polling=AsyncMock(side_effect=start_polling),
    )
    http_runner = SimpleNamespace(
        setup=AsyncMock(side_effect=lambda: events.append("http_setup")),
        cleanup=AsyncMock(side_effect=lambda: events.append("http_cleanup")),
    )
    http_site = SimpleNamespace(
        start=AsyncMock(side_effect=lambda: events.append("http_start")),
    )

    monkeypatch.setattr(application.web, "AppRunner", lambda _app: http_runner)
    monkeypatch.setattr(
        application.web,
        "TCPSite",
        lambda _runner, host, port: http_site,
    )
    monkeypatch.setattr(
        application,
        "get_settings",
        lambda: SimpleNamespace(
            bot_token=SecretStr("test-token"),
            log_level="INFO",
            owner_telegram_username="tr_ea_su_re",
            supabase_url="http://localhost:54321",
            supabase_service_role_key=SecretStr("test-service-role-key"),
            paystack_secret_key=None,
            paystack_webhook_secret=None,
            http_host="127.0.0.1",
            port=8080,
        ),
    )
    monkeypatch.setattr(application, "configure_logging", MagicMock())
    monkeypatch.setattr(application, "Bot", lambda token: bot)
    monkeypatch.setattr(application, "Dispatcher", lambda storage: dispatcher)
    monkeypatch.setattr(application, "register_bot_commands", register_commands)

    await application.main()

    assert events == [
        "http_setup",
        "http_start",
        "register_commands",
        "start_polling",
        "http_cleanup",
    ]
    dispatcher.start_polling.assert_awaited_once()
    assert dispatcher.start_polling.await_args.kwargs["owner_telegram_username"] == (
        "tr_ea_su_re"
    )
    http_runner.setup.assert_awaited_once()
    http_site.start.assert_awaited_once()
    http_runner.cleanup.assert_awaited_once()
    close_session.assert_awaited_once()
