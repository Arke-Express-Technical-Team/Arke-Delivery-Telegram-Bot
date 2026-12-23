"""Tests for the Telegram command menu and start command behavior."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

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
