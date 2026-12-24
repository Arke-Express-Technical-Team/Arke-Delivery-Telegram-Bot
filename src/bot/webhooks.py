"""HTTP health, Telegram update, and Paystack webhook endpoints."""

import hmac
import json
import logging
from collections.abc import Mapping
from typing import Any

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Update
from aiohttp import web
from pydantic import ValidationError

from bot.messages import PAYMENT_SUCCESS_MESSAGE
from services.paystack_service import (
    InvalidPaystackWebhookPayload,
    InvalidPaystackWebhookSignature,
    PaystackNotConfiguredError,
    PaystackPaymentService,
    PaystackServiceError,
)

logger = logging.getLogger(__name__)
TELEGRAM_WEBHOOK_PATH = "/webhooks/telegram"


async def health_handler(_: web.Request) -> web.Response:
    """Provide a simple deployment health check."""
    return web.json_response({"status": "ok"})


def create_http_app(
    payment_service: PaystackPaymentService,
    bot: Bot,
    dispatcher: Dispatcher,
    *,
    telegram_webhook_secret: str,
    workflow_data: Mapping[str, Any],
) -> web.Application:
    """Build one HTTP app for both Telegram updates and Paystack events."""
    app = web.Application(client_max_size=1024 * 1024)
    app.router.add_get("/healthz", health_handler)

    async def telegram_webhook_handler(request: web.Request) -> web.Response:
        supplied_secret = request.headers.get(
            "X-Telegram-Bot-Api-Secret-Token",
            "",
        )
        if not hmac.compare_digest(supplied_secret, telegram_webhook_secret):
            return web.Response(status=401, text="Invalid Telegram webhook secret.")

        try:
            payload = json.loads(await request.read())
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
            return web.Response(status=400, text="Invalid Telegram update JSON.")

        if not isinstance(payload, dict):
            return web.Response(status=400, text="Telegram update must be a JSON object.")

        try:
            update = Update.model_validate(payload, context={"bot": bot})
        except ValidationError:
            return web.Response(status=400, text="Invalid Telegram update payload.")

        try:
            await dispatcher.feed_update(bot, update, **workflow_data)
        except Exception:
            logger.exception(
                "Telegram webhook update processing failed for update_id=%s",
                update.update_id,
            )
            return web.Response(status=500, text="Telegram update processing failed.")

        return web.Response(status=200, text="OK")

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

    app.router.add_post(TELEGRAM_WEBHOOK_PATH, telegram_webhook_handler)
    app.router.add_post("/webhooks/paystack", paystack_webhook_handler)
    return app
