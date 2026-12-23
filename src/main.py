"""Application composition root."""

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from pydantic import ValidationError

from bot.commands import register_bot_commands
from bot.handlers.delivery import router as delivery_router
from bot.handlers.errors import router as error_router
from bot.handlers.start import router as start_router
from core.config import get_settings
from core.logging import configure_logging
from repositories.delivery_request_repository import InMemoryDeliveryRequestRepository
from services.delivery_service import DeliveryService
from services.location_service import LocationService
from services.pricing_service import PricingService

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
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.include_router(start_router)
    dispatcher.include_router(delivery_router)
    dispatcher.include_router(error_router)

    location_provider = LocationService()
    delivery_service = DeliveryService(PricingService())
    delivery_request_repository = InMemoryDeliveryRequestRepository()

    logger.info("Starting Arke Delivery Telegram Bot")
    try:
        await register_bot_commands(bot)
        await dispatcher.start_polling(
            bot,
            location_provider=location_provider,
            delivery_service=delivery_service,
            delivery_request_repository=delivery_request_repository,
            owner_telegram_username=settings.owner_telegram_username,
        )
    finally:
        await bot.session.close()
        logger.info("Bot stopped")


if __name__ == "__main__":
    asyncio.run(main())
