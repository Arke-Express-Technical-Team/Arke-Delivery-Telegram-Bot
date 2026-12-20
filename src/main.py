"""Application composition root."""
import asyncio
import logging

from aiogram import Bot, Dispatcher
from pydantic import ValidationError

from bot.handlers.errors import router as error_router
from bot.handlers.start import router as start_router
from core.config import get_settings
from core.logging import configure_logging

logger = logging.getLogger(__name__)


async def main() -> None:
    try:
        settings = get_settings()
    except ValidationError:
        # Pydantic validation errors can contain supplied input values. Do not
        # log or print them because configuration may contain credentials.
        logging.basicConfig(level=logging.ERROR)
        logger.error("Application configuration is invalid; check required settings.")
        raise SystemExit(2) from None

    configure_logging(settings.log_level)
    bot = Bot(token=settings.bot_token.get_secret_value())
    dispatcher = Dispatcher()
    dispatcher.include_router(start_router)
    dispatcher.include_router(error_router)
    logger.info("Starting Arke Delivery Telegram Bot")
    try:
        await dispatcher.start_polling(bot)
    finally:
        await bot.session.close()
        logger.info("Bot stopped")


if __name__ == "__main__":
    asyncio.run(main())
