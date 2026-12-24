"""HTTP route tests for health, Telegram updates, and Paystack webhooks."""

from asyncio import run as run_async
from types import SimpleNamespace
from unittest.mock import AsyncMock


TELEGRAM_SECRET = "telegram-test-secret-" + ("x" * 20)


class FakePaymentService:
    webhook_is_configured = True

    def __init__(self) -> None:
        from services.paystack_service import PaystackWebhookResult

        self.result = PaystackWebhookResult(
            delivery_request_id="delivery-123",
            customer_telegram_id=123456789,
        )

    async def handle_webhook(
        self,
        raw_body: bytes,
        headers: dict[str, str],
    ):
        from services.paystack_service import InvalidPaystackWebhookSignature

        if headers.get("x-test-invalid") == "1":
            raise InvalidPaystackWebhookSignature("invalid")
        assert raw_body == b'{"event":"charge.success"}'
        return self.result


def make_client(app):
    from aiohttp.test_utils import TestClient, TestServer

    return TestClient(TestServer(app))


def make_app(
    service: FakePaymentService,
    bot: SimpleNamespace,
    dispatcher: SimpleNamespace | None = None,
):
    from bot.webhooks import create_http_app

    if dispatcher is None:
        dispatcher = SimpleNamespace(feed_update=AsyncMock())
    return create_http_app(
        service,  # type: ignore[arg-type]
        bot,  # type: ignore[arg-type]
        dispatcher,  # type: ignore[arg-type]
        telegram_webhook_secret=TELEGRAM_SECRET,
        workflow_data={"location_provider": "test-locations"},
    )


def test_health_endpoint_and_verified_payment_notification() -> None:
    async def run() -> None:
        service = FakePaymentService()
        bot = SimpleNamespace(send_message=AsyncMock())
        app = make_app(service, bot)

        async with make_client(app) as client:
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
        assert bot.send_message.await_args.args[0] == 123456789
        assert "delivery-123" in bot.send_message.await_args.args[1]

    run_async(run())


def test_paystack_endpoint_rejects_invalid_signature() -> None:
    async def run() -> None:
        service = FakePaymentService()
        bot = SimpleNamespace(send_message=AsyncMock())
        app = make_app(service, bot)

        async with make_client(app) as client:
            response = await client.post(
                "/webhooks/paystack",
                data=b'{"event":"charge.success"}',
                headers={"Content-Type": "application/json", "x-test-invalid": "1"},
            )

        assert response.status == 401
        bot.send_message.assert_not_awaited()

    run_async(run())


def test_telegram_webhook_dispatches_valid_updates_with_application_dependencies() -> None:
    async def run() -> None:
        service = FakePaymentService()
        bot = SimpleNamespace(send_message=AsyncMock())
        dispatcher = SimpleNamespace(feed_update=AsyncMock())
        app = make_app(service, bot, dispatcher)

        async with make_client(app) as client:
            response = await client.post(
                "/webhooks/telegram",
                data=b'{"update_id":42}',
                headers={
                    "Content-Type": "application/json",
                    "X-Telegram-Bot-Api-Secret-Token": TELEGRAM_SECRET,
                },
            )

        assert response.status == 200
        dispatcher.feed_update.assert_awaited_once()
        args = dispatcher.feed_update.await_args
        assert args.args[0] is bot
        assert args.args[1].update_id == 42
        assert args.kwargs["location_provider"] == "test-locations"

    run_async(run())


def test_telegram_webhook_rejects_missing_or_invalid_secret() -> None:
    async def run() -> None:
        service = FakePaymentService()
        bot = SimpleNamespace(send_message=AsyncMock())
        dispatcher = SimpleNamespace(feed_update=AsyncMock())
        app = make_app(service, bot, dispatcher)

        async with make_client(app) as client:
            missing = await client.post(
                "/webhooks/telegram",
                data=b'{"update_id":42}',
            )
            invalid = await client.post(
                "/webhooks/telegram",
                data=b'{"update_id":42}',
                headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
            )

        assert missing.status == 401
        assert invalid.status == 401
        dispatcher.feed_update.assert_not_awaited()

    run_async(run())


def test_telegram_webhook_rejects_malformed_or_invalid_update_payloads() -> None:
    async def run() -> None:
        service = FakePaymentService()
        bot = SimpleNamespace(send_message=AsyncMock())
        dispatcher = SimpleNamespace(feed_update=AsyncMock())
        app = make_app(service, bot, dispatcher)

        async with make_client(app) as client:
            malformed = await client.post(
                "/webhooks/telegram",
                data=b'not-json',
                headers={"X-Telegram-Bot-Api-Secret-Token": TELEGRAM_SECRET},
            )
            invalid = await client.post(
                "/webhooks/telegram",
                data=b'{"not_update_id":42}',
                headers={"X-Telegram-Bot-Api-Secret-Token": TELEGRAM_SECRET},
            )

        assert malformed.status == 400
        assert invalid.status == 400
        dispatcher.feed_update.assert_not_awaited()

    run_async(run())
