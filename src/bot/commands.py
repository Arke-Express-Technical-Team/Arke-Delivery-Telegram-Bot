"""Central registry and Telegram registration for supported bot commands."""

from aiogram import Bot
from aiogram.types import BotCommand

START_COMMAND = "start"

BOT_COMMANDS: tuple[BotCommand, ...] = (
    BotCommand(
        command=START_COMMAND,
        description="Start a delivery request.",
    ),
)


async def register_bot_commands(bot: Bot) -> None:
    """Publish the supported command menu to Telegram."""
    await bot.set_my_commands(list(BOT_COMMANDS))
