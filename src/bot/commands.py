"""Central registry and Telegram registration for supported bot commands."""

from aiogram import Bot
from aiogram.types import BotCommand, BotCommandScopeChat, BotCommandScopeDefault

START_COMMAND = "start"

BOT_COMMANDS: tuple[BotCommand, ...] = (
    BotCommand(
        command=START_COMMAND,
        description="Start a delivery request.",
    ),
)

ADMIN_COMMANDS = [BotCommand(command=START_COMMAND, description="Open the operations dashboard.")]
COURIER_COMMANDS = [BotCommand(command=START_COMMAND, description="Open your courier menu.")]


async def register_bot_commands(
    bot: Bot,
    admin_ids: frozenset[int] = frozenset(),
    courier_ids: frozenset[int] = frozenset(),
) -> None:
    """Publish the supported command menu to Telegram."""
    await bot.set_my_commands(list(BOT_COMMANDS), scope=BotCommandScopeDefault())
    for user_id in sorted(courier_ids - admin_ids):
        await bot.set_my_commands(COURIER_COMMANDS, scope=BotCommandScopeChat(chat_id=user_id))
    for user_id in sorted(admin_ids):
        await bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=user_id))
