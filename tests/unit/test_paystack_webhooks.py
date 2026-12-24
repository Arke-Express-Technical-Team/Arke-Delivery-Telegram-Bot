"""HTTP route tests for health and Paystack webhook delivery."""

from collections.abc import Mapping
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp.test_utils import TestClient, TestServer

from bot.webhooks import create_http_app
from services.paystack_service import (
    InvalidPaystackWebhookSignature,
    PaystackWebhookResult,
)


class FakePaymentService:
    webhook_is_configured = True

    def __init__(self) -> None:
        self.result = PaystackWebhookResult(
            delivery_request_id="delivery-123",
            customer_telegram_id=123456789,
        )

    async def handle_webhook(
        self,
        raw_body: bytes,
        headers: Mapping[str, str],
    ) -> PaystackWebhookResult:
        if headers.get("x-test-invalid") == "1":
            raise InvalidPaystackWebhookSignature("invalid")
        assert raw_body == b'{"event":"charge.success"}'
        return self.result


@pytest.mark.asyncio
async def test_health_endpoint_and_verified_payment_notification() -> None:
    service = FakePaymentService()
    bot = SimpleNamespace(send_message=AsyncMock())
    app = create_http_app(service, bot)  # type: ignore[arg-type]

    async with TestClient(TestServer(app)) as client:
        health = await client.get("/healthz")
        health_payload = await health.json()
        webhook = await client.post(
            "/webhooks/paystack",
            data=b'{"event":"charge.success"}',
            headers={"Content-Type": "application/json"},
        )

    assert health.status == 200
    assert health_payload == {"status": "ok"}
    assert webhook.status == 200
    bot.send_message.assert_awaited_once()
    assert bot.send_message.await_args.args == (123456789,)
    assert "delivery-123" in bot.send_message.await_args.args[1]


@pytest.mark.asyncio
async def test_webhook_endpoint_rejects_invalid_signature() -> None:
    service = FakePaymentService()
    bot = SimpleNamespace(send_message=AsyncMock())
    app = create_http_app(service, bot)  # type: ignore[arg-type]

    async with TestClient(TestServer(app)) as client:
        response = await client.post(
            "/webhooks/paystack",
            data=b'{"event":"charge.success"}',
            headers={"Content-Type": "application/json", "x-test-invalid": "1"},
        )

    assert response.status == 401
    bot.send_message.assert_not_awaited()
