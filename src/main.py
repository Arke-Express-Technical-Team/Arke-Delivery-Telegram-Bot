"""Application composition root."""
import asyncio
import logging

from aiogram import Bot, Dispatcher

from bot.handlers.start import router as start_router
from core.config import get_settings
from core.logging import configure_logging

logger = logging.getLogger(__name__)


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    bot = Bot(token=settings.bot_token.get_secret_value())
    dispatcher = Dispatcher()
    dispatcher.include_router(start_router)
    logger.info("Starting Arke Delivery Telegram Bot")
    try:
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()
        logger.info("Bot stopped")


if __name__ == "__main__":
    asyncio.run(main())
