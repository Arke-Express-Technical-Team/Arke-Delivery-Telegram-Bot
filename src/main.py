"""Application composition root."""

import asyncio
import logging
import signal

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiohttp import web
from pydantic import ValidationError

from bot.commands import register_bot_commands
from bot.handlers.delivery import router as delivery_router
from bot.handlers.errors import router as error_router
from bot.handlers.payment import router as payment_router
from bot.handlers.start import router as start_router
from bot.webhooks import create_http_app
from core.config import get_settings
from core.logging import configure_logging
from repositories.delivery_request_repository import SupabaseDeliveryRequestRepository
from repositories.payment_repository import SupabasePaymentRepository
from services.delivery_service import DeliveryService
from services.location_service import LocationService
from services.paystack_service import PaystackGateway, PaystackPaymentService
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
    dispatcher.include_router(payment_router)
    dispatcher.include_router(error_router)

    location_provider = LocationService()
    delivery_service = DeliveryService(PricingService())
    delivery_request_repository = SupabaseDeliveryRequestRepository(
        settings.supabase_url,
        settings.supabase_service_role_key.get_secret_value(),
    )
    payment_repository = SupabasePaymentRepository(
        settings.supabase_url,
        settings.supabase_service_role_key.get_secret_value(),
    )
    paystack_secret_key = (
        settings.paystack_secret_key.get_secret_value()
        if settings.paystack_secret_key is not None
        else None
    )
    webhook_secret = (
        settings.paystack_webhook_secret.get_secret_value()
        if settings.paystack_webhook_secret is not None
        else None
    )
    payment_service = PaystackPaymentService(
        PaystackGateway(paystack_secret_key),
        payment_repository,
        delivery_request_repository,
        webhook_secret=webhook_secret,
        legacy_webhook_secret=paystack_secret_key,
    )

    logger.info("Starting Arke Delivery Telegram Bot")
    runner = web.AppRunner(create_http_app(payment_service, bot))
    try:
        await runner.setup()
        site = web.TCPSite(runner, host=settings.http_host, port=settings.port)
        await site.start()
        await register_bot_commands(bot)
        await dispatcher.start_polling(
            bot,
            location_provider=location_provider,
            delivery_service=delivery_service,
            delivery_request_repository=delivery_request_repository,
            payment_service=payment_service,
            owner_telegram_username=settings.owner_telegram_username,
        )
    finally:
        await runner.cleanup()
        await bot.session.close()
        logger.info("Bot stopped")


if __name__ == "__main__":
    asyncio.run(main())
