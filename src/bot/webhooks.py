"""HTTP health and Paystack webhook endpoints served beside Telegram polling."""

import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiohttp import web

from bot.messages import PAYMENT_SUCCESS_MESSAGE
from services.paystack_service import (
    InvalidPaystackWebhookPayload,
    InvalidPaystackWebhookSignature,
    PaystackNotConfiguredError,
    PaystackPaymentService,
    PaystackServiceError,
)

logger = logging.getLogger(__name__)


async def health_handler(_: web.Request) -> web.Response:
    """Provide a simple deployment health check."""
    return web.json_response({"status": "ok"})


def create_http_app(
    payment_service: PaystackPaymentService,
    bot: Bot,
) -> web.Application:
    """Build the aiohttp app without exposing repository credentials to routes."""
    app = web.Application(client_max_size=1024 * 1024)
    app.router.add_get("/healthz", health_handler)

    async def paystack_webhook_handler(request: web.Request) -> web.Response:
        if not payment_service.webhook_is_configured:
            return web.Response(status=503, text="Webhook verification is not configured.")

        raw_body = await request.read()
        try:
            result = await payment_service.handle_webhook(raw_body, request.headers)
        except InvalidPaystackWebhookSignature:
            return web.Response(status=401, text="Invalid webhook signature.")
        except InvalidPaystackWebhookPayload:
            return web.Response(status=400, text="Invalid webhook payload.")
        except PaystackNotConfiguredError:
            return web.Response(status=503, text="Webhook verification is not configured.")
        except PaystackServiceError:
            logger.exception("Paystack webhook processing failed")
            return web.Response(status=500, text="Webhook processing failed.")
        except Exception:
            logger.exception("Unexpected Paystack webhook processing error")
            return web.Response(status=500, text="Webhook processing failed.")

        if result.customer_telegram_id is not None and result.delivery_request_id:
            try:
                await bot.send_message(
                    result.customer_telegram_id,
                    PAYMENT_SUCCESS_MESSAGE.format(
                        request_id=result.delivery_request_id,
                    ),
                )
            except TelegramAPIError:
                logger.exception(
                    "Could not send payment confirmation for delivery request %s",
                    result.delivery_request_id,
                )
        return web.Response(status=200, text="OK")

    app.router.add_post("/webhooks/paystack", paystack_webhook_handler)
    return app
