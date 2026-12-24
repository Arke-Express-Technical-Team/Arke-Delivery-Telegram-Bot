"""Telegram handler tests for Paystack checkout handoff."""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from bot.handlers.payment import collect_payment_email_handler
from bot.messages import INVALID_PAYMENT_EMAIL_MESSAGE
from models.delivery import PaymentAttempt


def make_state() -> SimpleNamespace:
    return SimpleNamespace(
        get_data=AsyncMock(return_value={"delivery_request_id": "delivery-123"}),
        clear=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_invalid_email_is_rejected_without_starting_checkout() -> None:
    message = SimpleNamespace(text="invalid-email", answer=AsyncMock())
    state = make_state()
    service = SimpleNamespace(
        is_configured=True,
        start_checkout=AsyncMock(),
    )

    await collect_payment_email_handler(message, state, service)

    message.answer.assert_awaited_once_with(INVALID_PAYMENT_EMAIL_MESSAGE)
    service.start_checkout.assert_not_awaited()
    state.clear.assert_not_awaited()


@pytest.mark.asyncio
async def test_valid_email_returns_hosted_checkout_button() -> None:
    message = SimpleNamespace(text="customer@example.com", answer=AsyncMock())
    state = make_state()
    attempt = PaymentAttempt(
        delivery_request_id="delivery-123",
        provider_reference="arke-reference",
        amount=Decimal("700.00"),
        customer_email="customer@example.com",
        checkout_url="https://checkout.paystack.com/test-session",
    )
    service = SimpleNamespace(
        is_configured=True,
        start_checkout=AsyncMock(return_value=attempt),
    )

    await collect_payment_email_handler(message, state, service)

    service.start_checkout.assert_awaited_once_with("delivery-123", "customer@example.com")
    state.clear.assert_awaited_once()
    keyboard = message.answer.await_args.kwargs["reply_markup"]
    button = keyboard.inline_keyboard[0][0]
    assert button.url == attempt.checkout_url
    assert button.text == "Pay securely with Paystack"
    assert "NGN 700.00" in message.answer.await_args.args[0]


@pytest.mark.asyncio
async def test_payment_unavailable_message_clears_pending_email_state() -> None:
    message = SimpleNamespace(text="customer@example.com", answer=AsyncMock())
    state = make_state()
    service = SimpleNamespace(
        is_configured=False,
        start_checkout=AsyncMock(),
    )

    await collect_payment_email_handler(message, state, service)

    assert "temporarily unavailable" in message.answer.await_args.args[0]
    service.start_checkout.assert_not_awaited()
    state.clear.assert_awaited_once()
