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
from repositories.delivery_request_repository import SupabaseDeliveryRequestRepository
from services.delivery_service import DeliveryService
from services.location_service import LocationService
from services.pricing_service import PricingService

logger = logging.getLogger(__name__)


async def main() -> None:
    try:
        settings = get_settings()
    except ValidationError:
        logging.basicConfig(level=logging.ERROR)
        logger.error("Application configuration is invalid; check required settings.")
        raise SystemExit(2) from None

    if not settings.supabase_url or not settings.supabase_service_role_key:
        logger.error(
            "Supabase configuration is missing; set SUPABASE_URL and "
            "SUPABASE_SERVICE_ROLE_KEY before starting the bot."
        )
        raise SystemExit(2)

    configure_logging(settings.log_level)
    bot = Bot(token=settings.bot_token.get_secret_value())
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.include_router(start_router)
    dispatcher.include_router(delivery_router)
    dispatcher.include_router(error_router)

    location_provider = LocationService()
    delivery_service = DeliveryService(PricingService())
    delivery_request_repository = SupabaseDeliveryRequestRepository(
        settings.supabase_url,
        settings.supabase_service_role_key.get_secret_value(),
    )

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
