"""Application composition root."""

import asyncio
import logging
import signal

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiohttp import web
from pydantic import ValidationError

from bot.commands import register_bot_commands
from bot.handlers.admin import router as admin_router
from bot.handlers.admin_dispatch import router as admin_dispatch_router
from bot.handlers.admin_operations import router as admin_operations_router
from bot.handlers.courier import router as courier_router
from bot.handlers.customer_deliveries import router as customer_deliveries_router
from bot.handlers.customer_delivery_actions import router as customer_delivery_actions_router
from bot.handlers.delivery import router as delivery_router
from bot.handlers.errors import router as error_router
from bot.handlers.payment import router as payment_router
from bot.handlers.start import router as start_router
from bot.handlers.support import router as support_router
from bot.webhooks import create_http_app
from core.config import get_settings
from core.logging import configure_logging
from repositories.delivery_request_repository import SupabaseDeliveryRequestRepository
from repositories.payment_repository import SupabasePaymentRepository
from repositories.operations_repository import SupabaseOperationsRepository
from repositories.webhook_repository import SupabaseWebhookRepository
from services.delivery_service import DeliveryService
from services.location_service import LocationService
from services.paystack_service import PaystackGateway, PaystackPaymentService
from services.paystack_webhook_worker import PaystackWebhookWorker
from services.pricing_service import PricingService
from services.telegram_username_service import TelegramUsernameResolver
from services.operations_contracts import OperationsRepository

logger = logging.getLogger(__name__)


async def wait_for_shutdown() -> None:
    """Keep the HTTP server alive until the host sends SIGINT or SIGTERM."""
    loop = asyncio.get_running_loop()
    shutdown_event = asyncio.Event()
    handled_signals = (signal.SIGINT, signal.SIGTERM)
    registered_signals: list = []
    for shutdown_signal in handled_signals:
        try:
            loop.add_signal_handler(shutdown_signal, shutdown_event.set)
        except NotImplementedError:
            continue
        else:
            registered_signals.append(shutdown_signal)
    try:
        await shutdown_event.wait()
    finally:
        for shutdown_signal in registered_signals:
            loop.remove_signal_handler(shutdown_signal)


async def run_customer_confirmation_reminders(
    repository: OperationsRepository,
    *,
    reminder_hours: int,
    admin_telegram_user_ids: frozenset[int],
) -> None:
    """Schedule reminders and overdue issues without mutating delivery lifecycle state."""
    while True:
        try:
            created = await repository.enqueue_customer_confirmation_reminders(
                reminder_hours,
                tuple(sorted(admin_telegram_user_ids)),
            )
            if created:
                logger.info("Queued %s customer confirmation reminder(s)", created)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Could not enqueue customer confirmation reminders")
        await asyncio.sleep(300)


async def main() -> None:
    try:
        settings = get_settings()
    except ValidationError as error:
        logging.basicConfig(level=logging.ERROR)
        fields = ", ".join(
            f"{'.'.join(map(str, item['loc']))}: {item['type']}"
            for item in error.errors(include_input=False, include_url=False)
        )
        logger.error("Application configuration is invalid (%s).", fields)
        raise SystemExit(2) from None

    if not settings.supabase_url or not settings.supabase_service_role_key:
        logger.error(
            "Supabase configuration is missing; set SUPABASE_URL and "
            "SUPABASE_SERVICE_ROLE_KEY before starting the bot."
        )
        raise SystemExit(2)

    if not settings.telegram_webhook_url or not settings.telegram_webhook_secret:
        logger.error(
            "Telegram webhook configuration is missing; set TELEGRAM_WEBHOOK_URL "
            "and TELEGRAM_WEBHOOK_SECRET before starting the bot."
        )
        raise SystemExit(2)

    configure_logging(settings.log_level)
    bot = Bot(token=settings.bot_token.get_secret_value())
    telegram_username_resolver = TelegramUsernameResolver(bot)
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.include_router(start_router)
    dispatcher.include_router(admin_dispatch_router)
    dispatcher.include_router(admin_operations_router)
    dispatcher.include_router(admin_router)
    dispatcher.include_router(courier_router)
    dispatcher.include_router(delivery_router)
    dispatcher.include_router(customer_delivery_actions_router)
    dispatcher.include_router(customer_deliveries_router)
    dispatcher.include_router(payment_router)
    dispatcher.include_router(support_router)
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
    webhook_repository = SupabaseWebhookRepository(
        settings.supabase_url,
        settings.supabase_service_role_key.get_secret_value(),
    )
    operations_repository = SupabaseOperationsRepository(
        settings.supabase_url,
        settings.supabase_service_role_key.get_secret_value(),
    )
    paystack_secret_key = (
        settings.paystack_secret_key.get_secret_value()
        if settings.paystack_secret_key is not None
        else None
    )
    paystack_webhook_secret = (
        settings.paystack_webhook_secret.get_secret_value()
        if settings.paystack_webhook_secret is not None
        else None
    )
    payment_service = PaystackPaymentService(
        PaystackGateway(paystack_secret_key),
        payment_repository,
        delivery_request_repository,
        webhook_secret=paystack_webhook_secret,
        legacy_webhook_secret=paystack_secret_key,
        webhook_repository=webhook_repository,
    )
    admin_telegram_user_ids = settings.authorized_admin_telegram_user_ids
    courier_telegram_user_ids = settings.authorized_courier_telegram_user_ids
    telegram_webhook_secret = settings.telegram_webhook_secret.get_secret_value()
    workflow_data = {
        "location_provider": location_provider,
        "delivery_service": delivery_service,
        "delivery_request_repository": delivery_request_repository,
        "payment_service": payment_service,
        "operations_repository": operations_repository,
        "owner_telegram_username": settings.owner_telegram_username,
        "admin_telegram_user_ids": admin_telegram_user_ids,
        "courier_telegram_user_ids": courier_telegram_user_ids,
        "telegram_username_resolver": telegram_username_resolver,
    }

    http_app = create_http_app(
        payment_service,
        bot,
        dispatcher,
        telegram_webhook_secret=telegram_webhook_secret,
        workflow_data=workflow_data,
    )
    runner = web.AppRunner(http_app)
    webhook_worker = PaystackWebhookWorker(
        payment_service,
        payment_repository,
        webhook_repository,
        bot,
        admin_telegram_user_ids=admin_telegram_user_ids,
        pending_attempts=payment_repository.list_pending_for_reconciliation,
        telegram_username_resolver=telegram_username_resolver,
    )
    worker_task: asyncio.Task[None] | None = None
    reminder_task: asyncio.Task[None] | None = None
    try:
        await runner.setup()
        site = web.TCPSite(runner, host=settings.http_host, port=settings.port)
        await site.start()
        await register_bot_commands(bot, admin_telegram_user_ids, courier_telegram_user_ids)

        webhook_registered = await bot.set_webhook(
            url=settings.telegram_webhook_url,
            secret_token=telegram_webhook_secret,
            allowed_updates=dispatcher.resolve_used_update_types(),
            drop_pending_updates=False,
        )
        if not webhook_registered:
            raise RuntimeError("Telegram did not confirm the webhook registration.")

        logger.info("Arke Express Telegram webhook server is ready")
        logger.info("Paystack webhook endpoint is available at /webhooks/paystack")
        worker_task = asyncio.create_task(
            webhook_worker.run_forever(),
            name="paystack-webhook-outbox-worker",
        )
        reminder_task = asyncio.create_task(
            run_customer_confirmation_reminders(
                operations_repository,
                reminder_hours=settings.customer_confirmation_reminder_hours,
                admin_telegram_user_ids=admin_telegram_user_ids,
            ),
            name="customer-confirmation-reminders",
        )
        await wait_for_shutdown()
    finally:
        if worker_task is not None:
            worker_task.cancel()
            await asyncio.gather(worker_task, return_exceptions=True)
        if reminder_task is not None:
            reminder_task.cancel()
            await asyncio.gather(reminder_task, return_exceptions=True)
        await runner.cleanup()
        await bot.session.close()
        logger.info("Bot stopped")


if __name__ == "__main__":
    asyncio.run(main())
