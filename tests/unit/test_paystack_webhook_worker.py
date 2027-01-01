"""Tests for durable Paystack event processing and notification retries."""

from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from models.delivery import (
    DeliveryRequest,
    Location,
    PaymentAttempt,
    PricingResult,
)
from services.paystack_webhook_worker import PaystackWebhookWorker


@pytest.mark.asyncio
async def test_notification_queue_progresses_when_event_claim_times_out():
    repository = FakeWebhookRepository()
    repository.claim_events = AsyncMock(side_effect=TimeoutError())
    bot = type("FakeBot", (), {"send_message": AsyncMock()})()
    worker = PaystackWebhookWorker(
        fake_payment_service(),  # type: ignore[arg-type]
        FakePayments(),  # type: ignore[arg-type]
        repository,  # type: ignore[arg-type]
        bot,  # type: ignore[arg-type]
    )

    await worker.run_once()

    bot.send_message.assert_awaited_once()
    assert repository.sent_notifications == ["notification-123"]


class FakePayments:
    async def get_by_reference(self, reference: str):
        assert reference == "arke-reference"
        return PaymentAttempt(
            delivery_request_id="delivery-123",
            provider_reference=reference,
            amount=Decimal("700.00"),
        )


class FakeWebhookRepository:
    def __init__(self) -> None:
        self.events = [
            {
                "id": "event-123",
                "event_type": "charge.success",
                "payload": {"event": "charge.success", "data": {"reference": "arke-reference"}},
            }
        ]
        self.notifications = [
            {
                "id": "notification-123",
                "telegram_chat_id": 123456789,
                "delivery_request_id": "delivery-123",
            }
        ]
        self.completed: list[dict] = []
        self.retried_events: list[tuple[str, str]] = []
        self.sent_notifications: list[str] = []
        self.retried_notifications: list[tuple[str, str]] = []

    async def claim_events(self, limit: int = 10):
        events, self.events = self.events[:limit], self.events[limit:]
        return events

    async def complete_event(self, **kwargs):
        self.completed.append(kwargs)
        return {"duplicate": False}

    async def retry_event(self, event_id: str, error: str):
        self.retried_events.append((event_id, error))

    async def claim_notifications(self, limit: int = 20):
        notifications, self.notifications = (
            self.notifications[:limit],
            self.notifications[limit:],
        )
        return notifications

    async def mark_notification_sent(self, notification_id: str):
        self.sent_notifications.append(notification_id)

    async def retry_notification(self, notification_id: str, error: str):
        self.retried_notifications.append((notification_id, error))


def fake_payment_service():
    return type(
        "FakePaymentService",
        (),
        {
            "_verify_successful_transaction": AsyncMock(
                return_value={
                    "id": 987654,
                    "channel": "bank",
                    "status": "success",
                    "reference": "arke-reference",
                }
            ),
            "get_delivery_reference_code": AsyncMock(return_value="ARK-7K3F"),
            "get_delivery_request_for_notification": AsyncMock(
                return_value=DeliveryRequest(
                    pickup=Location("peter", "Peter"),
                    dropoff=Location("lydia", "Lydia"),
                    price=PricingResult(Decimal("850.00"), "NGN"),
                    customer_telegram_id=123456789,
                    customer_telegram_username="sample_customer",
                    reference_code="ARK-7K3F",
                )
            ),
        },
    )()


@pytest.mark.asyncio
async def test_worker_verifies_payment_completes_event_and_delivers_customer_outbox():
    payment_service = fake_payment_service()
    repository = FakeWebhookRepository()
    bot = type("FakeBot", (), {"send_message": AsyncMock()})()
    worker = PaystackWebhookWorker(
        payment_service,  # type: ignore[arg-type]
        FakePayments(),  # type: ignore[arg-type]
        repository,  # type: ignore[arg-type]
        bot,  # type: ignore[arg-type]
    )

    await worker.run_once()

    payment_service._verify_successful_transaction.assert_awaited_once()
    assert repository.completed == [
        {
            "event_id": "event-123",
            "payment_reference": "arke-reference",
            "successful": True,
            "provider_transaction_id": "987654",
            "payment_method": "bank_transfer",
            "provider_metadata": {"channel": "bank"},
            "admin_telegram_user_ids": (),
        }
    ]
    bot.send_message.assert_awaited_once()
    assert bot.send_message.await_args.args[0] == 123456789
    assert "ARK-7K3F" in bot.send_message.await_args.args[1]
    assert "delivery-123" not in bot.send_message.await_args.args[1]
    assert repository.sent_notifications == ["notification-123"]


@pytest.mark.asyncio
async def test_worker_enqueues_admin_recipient_ids_and_sends_review_button():
    payment_service = fake_payment_service()
    repository = FakeWebhookRepository()
    repository.notifications = [
        {
            "id": "admin-notification-123",
            "notification_type": "admin_paid_request",
            "telegram_chat_id": 987654321,
            "delivery_request_id": "delivery-123",
        }
    ]
    bot = type("FakeBot", (), {"send_message": AsyncMock()})()
    worker = PaystackWebhookWorker(
        payment_service,  # type: ignore[arg-type]
        FakePayments(),  # type: ignore[arg-type]
        repository,  # type: ignore[arg-type]
        bot,  # type: ignore[arg-type]
        admin_telegram_user_ids=frozenset({987654321, 123456789}),
    )

    await worker.run_once()

    assert repository.completed[0]["admin_telegram_user_ids"] == (
        123456789,
        987654321,
    )
    bot.send_message.assert_awaited_once()
    assert bot.send_message.await_args.args[0] == 987654321
    admin_message = bot.send_message.await_args.args[1]
    assert "paid" in admin_message
    assert "Peter" in admin_message
    assert "Lydia" in admin_message
    assert "NGN 850.00" in admin_message
    payment_service.get_delivery_request_for_notification.assert_awaited_once_with(
        "delivery-123"
    )
    markup = bot.send_message.await_args.kwargs["reply_markup"]
    assert markup.inline_keyboard[0][0].text == "View request"
    assert markup.inline_keyboard[0][0].callback_data == "admin:view:delivery-123"
    assert repository.sent_notifications == ["admin-notification-123"]


@pytest.mark.asyncio
async def test_worker_persists_retry_for_verification_and_telegram_failures():
    payment_service = type(
        "FakePaymentService",
        (),
        {
            "_verify_successful_transaction": AsyncMock(
                side_effect=RuntimeError("Paystack timeout")
            ),
            "get_delivery_reference_code": AsyncMock(return_value="ARK-7K3F"),
        },
    )()
    repository = FakeWebhookRepository()
    bot = type(
        "FakeBot",
        (),
        {"send_message": AsyncMock(side_effect=RuntimeError("Telegram unavailable"))},
    )()
    worker = PaystackWebhookWorker(
        payment_service,  # type: ignore[arg-type]
        FakePayments(),  # type: ignore[arg-type]
        repository,  # type: ignore[arg-type]
        bot,  # type: ignore[arg-type]
        admin_telegram_user_ids=frozenset({123456789}),
    )

    await worker.run_once()

    assert repository.completed == []
    assert repository.retried_events
    assert repository.retried_events[0][0] == "event-123"
    assert repository.sent_notifications == []
    assert repository.retried_notifications
    assert repository.retried_notifications[0][0] == "notification-123"


@pytest.mark.asyncio
async def test_worker_delivers_customer_acceptance_notification_from_outbox():
    payment_service = fake_payment_service()
    repository = FakeWebhookRepository()
    repository.events = []
    repository.notifications = [
        {
            "id": "accepted-notification-123",
            "notification_type": "delivery_accepted",
            "telegram_chat_id": 123456789,
            "delivery_request_id": "delivery-123",
            "payment_event_id": None,
        }
    ]
    bot = type("FakeBot", (), {"send_message": AsyncMock()})()
    worker = PaystackWebhookWorker(
        payment_service,  # type: ignore[arg-type]
        FakePayments(),  # type: ignore[arg-type]
        repository,  # type: ignore[arg-type]
        bot,  # type: ignore[arg-type]
    )

    await worker.run_once()

    payment_service.get_delivery_reference_code.assert_awaited_once_with("delivery-123")
    bot.send_message.assert_awaited_once_with(
        123456789,
        "<b>Delivery request accepted</b>\n\n"
        "Arke Express has accepted your delivery request <b>ARK-7K3F</b>.\n\n"
        "Your delivery is now being arranged. We will notify you when it is underway.",
        parse_mode="HTML",
    )
    assert repository.sent_notifications == ["accepted-notification-123"]
    assert repository.retried_notifications == []


@pytest.mark.asyncio
async def test_worker_retries_customer_acceptance_notification_when_telegram_fails():
    payment_service = fake_payment_service()
    repository = FakeWebhookRepository()
    repository.events = []
    repository.notifications = [
        {
            "id": "accepted-notification-456",
            "notification_type": "delivery_accepted",
            "telegram_chat_id": 123456789,
            "delivery_request_id": "delivery-123",
            "payment_event_id": None,
        }
    ]
    bot = type(
        "FakeBot",
        (),
        {"send_message": AsyncMock(side_effect=RuntimeError("Telegram unavailable"))},
    )()
    worker = PaystackWebhookWorker(
        payment_service,  # type: ignore[arg-type]
        FakePayments(),  # type: ignore[arg-type]
        repository,  # type: ignore[arg-type]
        bot,  # type: ignore[arg-type]
    )

    await worker.run_once()

    assert repository.sent_notifications == []
    assert repository.retried_notifications
    assert repository.retried_notifications[0][0] == "accepted-notification-456"
    assert "Telegram unavailable" in repository.retried_notifications[0][1]



@pytest.mark.asyncio
async def test_worker_sends_courier_assignment_route_details_from_outbox():
    payment_service = fake_payment_service()
    repository = FakeWebhookRepository()
    repository.events = []
    repository.notifications = [
        {
            "id": "courier-assignment-1",
            "notification_type": "delivery_assigned_courier",
            "notification_payload": {},
            "telegram_chat_id": 880051,
            "delivery_request_id": "delivery-123",
        }
    ]
    bot = type("FakeBot", (), {"send_message": AsyncMock()})()
    worker = PaystackWebhookWorker(
        payment_service,  # type: ignore[arg-type]
        FakePayments(),  # type: ignore[arg-type]
        repository,  # type: ignore[arg-type]
        bot,  # type: ignore[arg-type]
    )

    await worker.run_once()

    bot.send_message.assert_awaited_once()
    assert bot.send_message.await_args.args[0] == 880051
    message = bot.send_message.await_args.args[1]
    assert "ARK-7K3F" in message
    assert "Peter" in message
    assert "Lydia" in message
    assert "NGN 850.00" in message
    markup = bot.send_message.await_args.kwargs["reply_markup"]
    assert markup.inline_keyboard[0][0].callback_data == "courier:queue:active:0"
    assert repository.sent_notifications == ["courier-assignment-1"]


@pytest.mark.asyncio
async def test_worker_sends_customer_receipt_actions_after_courier_handoff():
    payment_service = fake_payment_service()
    repository = FakeWebhookRepository()
    repository.events = []
    repository.notifications = [
        {
            "id": "customer-handoff-1",
            "notification_type": "delivery_reported_customer",
            "telegram_chat_id": 123456789,
            "delivery_request_id": "delivery-123",
        }
    ]
    bot = type("FakeBot", (), {"send_message": AsyncMock()})()
    worker = PaystackWebhookWorker(
        payment_service,  # type: ignore[arg-type]
        FakePayments(),  # type: ignore[arg-type]
        repository,  # type: ignore[arg-type]
        bot,  # type: ignore[arg-type]
    )

    await worker.run_once()

    bot.send_message.assert_awaited_once()
    text = bot.send_message.await_args.args[1]
    assert "ARK-7K3F" in text
    markup = bot.send_message.await_args.kwargs["reply_markup"]
    callbacks = [
        button.callback_data
        for row in markup.inline_keyboard
        for button in row
    ]
    assert callbacks == [
        "deliveries:confirm:delivery-123",
        "deliveries:problem:delivery-123",
    ]
    assert repository.sent_notifications == ["customer-handoff-1"]


@pytest.mark.asyncio
async def test_operational_exception_notifications_display_usernames_not_ids():
    class FakeUsernameResolver:
        async def resolve_display_username(
            self, telegram_user_id: int, *, fallback_username: str | None = None
        ) -> str:
            usernames = {880051: "@courier_alpha", 123456789: "@customer_one"}
            return usernames.get(
                telegram_user_id,
                f"@{fallback_username}" if fallback_username else "Username unavailable",
            )

    payment_service = fake_payment_service()
    repository = FakeWebhookRepository()
    repository.events = []
    repository.notifications = [
        {
            "id": "courier-unable-notification",
            "notification_type": "courier_unable_to_deliver_admin",
            "telegram_chat_id": 987654321,
            "delivery_request_id": "delivery-123",
            "notification_payload": {
                "courier_id": 880051,
                "reason": "Unable to reach the drop-off",
            },
        },
        {
            "id": "customer-problem-notification",
            "notification_type": "customer_delivery_problem_admin",
            "telegram_chat_id": 987654321,
            "delivery_request_id": "delivery-123",
            "notification_payload": {"reason": "Customer has not received the item"},
        },
    ]
    bot = type("FakeBot", (), {"send_message": AsyncMock()})()
    worker = PaystackWebhookWorker(
        payment_service,  # type: ignore[arg-type]
        FakePayments(),  # type: ignore[arg-type]
        repository,  # type: ignore[arg-type]
        bot,  # type: ignore[arg-type]
        telegram_username_resolver=FakeUsernameResolver(),  # type: ignore[arg-type]
    )

    await worker.run_once()

    messages = [call.args[1] for call in bot.send_message.await_args_list]
    assert len(messages) == 2
    assert "@courier_alpha" in messages[0]
    assert "880051" not in messages[0]
    assert "@customer_one" in messages[1]
    assert "123456789" not in messages[1]
    assert repository.sent_notifications == [
        "courier-unable-notification",
        "customer-problem-notification",
    ]
