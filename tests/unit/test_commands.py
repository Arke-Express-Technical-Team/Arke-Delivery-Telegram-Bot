"""Tests for the Telegram command menu and webhook-only application startup."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.types import BotCommandScopeChat, BotCommandScopeDefault
from pydantic import SecretStr

import main as application
from bot.commands import BOT_COMMANDS, START_COMMAND, register_bot_commands
from bot.handlers.start import admin_start_handler, start_handler
from bot.messages import WELCOME_MESSAGE
from models.delivery import PaidDeliveryRequestPage


def test_command_registry_contains_only_the_supported_start_command() -> None:
    assert [(command.command, command.description) for command in BOT_COMMANDS] == [
        (START_COMMAND, "Start a delivery request."),
    ]


@pytest.mark.asyncio
async def test_register_bot_commands_publishes_the_central_command_list() -> None:
    bot = SimpleNamespace(set_my_commands=AsyncMock())
    await register_bot_commands(bot)  # type: ignore[arg-type]
    bot.set_my_commands.assert_awaited_once_with(list(BOT_COMMANDS), scope=BotCommandScopeDefault())


@pytest.mark.asyncio
async def test_register_bot_commands_uses_role_descriptions() -> None:
    bot = SimpleNamespace(set_my_commands=AsyncMock())
    await register_bot_commands(bot, frozenset({11}), frozenset({11, 22}))  # type: ignore[arg-type]
    calls = bot.set_my_commands.await_args_list
    assert len(calls) == 3
    assert calls[0].kwargs["scope"] == BotCommandScopeDefault()
    assert calls[1].kwargs["scope"] == BotCommandScopeChat(chat_id=22)
    assert calls[1].args[0][0].description == "Open your courier menu."
    assert calls[2].kwargs["scope"] == BotCommandScopeChat(chat_id=11)
    assert calls[2].args[0][0].description == "Open the operations dashboard."


@pytest.mark.asyncio
async def test_admin_start_handler_opens_the_paid_request_dashboard() -> None:
    message = SimpleNamespace(answer=AsyncMock())
    repository = SimpleNamespace(
        list_paid_for_review=AsyncMock(
            return_value=PaidDeliveryRequestPage(requests=(), total=0)
        )
    )

    await admin_start_handler(message, repository)  # type: ignore[arg-type]

    repository.list_paid_for_review.assert_awaited_once_with(limit=5, offset=0)
    message.answer.assert_awaited_once()
    assert "Arke Express Admin" in message.answer.await_args.args[0]
    assert "0 pending" in message.answer.await_args.args[0]
    assert message.answer.await_args.kwargs["parse_mode"] == "HTML"


@pytest.mark.asyncio
async def test_start_handler_replies_with_welcome_and_delivery_button() -> None:
    message = SimpleNamespace(answer=AsyncMock())
    await start_handler(message)  # type: ignore[arg-type]
    message.answer.assert_awaited_once()
    assert message.answer.await_args.args == (WELCOME_MESSAGE,)
    keyboard = message.answer.await_args.kwargs["reply_markup"]
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert [button.callback_data for button in buttons] == [
        "deliveries:open",
        "delivery:start",
        "support:help",
    ]


@pytest.mark.asyncio
async def test_main_registers_telegram_webhook_and_keeps_http_server_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    close_session = AsyncMock()
    set_webhook = AsyncMock(side_effect=lambda **_: events.append("set_webhook") or True)
    bot = SimpleNamespace(
        session=SimpleNamespace(close=close_session),
        set_webhook=set_webhook,
    )

    async def register_commands(_bot: object, _admin_ids: object, _courier_ids: object) -> None:
        events.append("register_commands")

    async def wait_for_shutdown() -> None:
        events.append("wait_for_shutdown")

    dispatcher = SimpleNamespace(
        include_router=MagicMock(),
        resolve_used_update_types=MagicMock(return_value=["message", "callback_query"]),
    )
    http_runner = SimpleNamespace(
        setup=AsyncMock(side_effect=lambda: events.append("http_setup")),
        cleanup=AsyncMock(side_effect=lambda: events.append("http_cleanup")),
    )
    http_site = SimpleNamespace(
        start=AsyncMock(side_effect=lambda: events.append("http_start")),
    )

    monkeypatch.setattr(application.web, "AppRunner", lambda _app: http_runner)
    monkeypatch.setattr(application.web, "TCPSite", lambda *_args, **_kwargs: http_site)
    monkeypatch.setattr(application, "wait_for_shutdown", wait_for_shutdown)
    monkeypatch.setattr(
        application,
        "get_settings",
        lambda: SimpleNamespace(
            bot_token=SecretStr("test-token"),
            log_level="INFO",
            owner_telegram_username="tr_ea_su_re",
            authorized_admin_telegram_user_ids=frozenset({123456789, 987654321}),
            authorized_courier_telegram_user_ids=frozenset({555666777}),
            supabase_url="http://localhost:54321",
            supabase_service_role_key=SecretStr("test-service-role-key"),
            paystack_secret_key=None,
            paystack_webhook_secret=None,
            telegram_webhook_url="https://bot.example.com/webhooks/telegram",
            telegram_webhook_secret=SecretStr("t" * 32),
            http_host="127.0.0.1",
            port=8080,
            customer_confirmation_reminder_hours=24,
        ),
    )
    monkeypatch.setattr(application, "configure_logging", MagicMock())
    monkeypatch.setattr(application, "Bot", lambda token: bot)
    monkeypatch.setattr(application, "Dispatcher", lambda storage: dispatcher)
    monkeypatch.setattr(application, "register_bot_commands", register_commands)
    captured_workflow_data: dict[str, object] = {}

    def create_http_app(*_args: object, **kwargs: object) -> object:
        captured_workflow_data.update(kwargs["workflow_data"])  # type: ignore[arg-type]
        return object()

    monkeypatch.setattr(application, "create_http_app", create_http_app)

    await application.main()

    assert captured_workflow_data["admin_telegram_user_ids"] == frozenset(
        {123456789, 987654321}
    )
    assert captured_workflow_data["courier_telegram_user_ids"] == frozenset({555666777})
    assert events == [
        "http_setup",
        "http_start",
        "register_commands",
        "set_webhook",
        "wait_for_shutdown",
        "http_cleanup",
    ]
    set_webhook.assert_awaited_once_with(
        url="https://bot.example.com/webhooks/telegram",
        secret_token="t" * 32,
        allowed_updates=["message", "callback_query"],
        drop_pending_updates=False,
    )
    dispatcher.resolve_used_update_types.assert_called_once_with()
    http_runner.setup.assert_awaited_once()
    http_site.start.assert_awaited_once()
    http_runner.cleanup.assert_awaited_once()
    close_session.assert_awaited_once()
