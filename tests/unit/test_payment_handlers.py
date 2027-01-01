"""Telegram handler tests for Paystack checkout handoff."""

from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import pytest
from aiogram.enums import ParseMode

from bot.handlers.payment import (
    _payment_request_message_values,
    cancel_pending_delivery_request_handler,
    collect_payment_email_handler,
    start_payment_email_handler,
)
from bot.messages import (
    INVALID_PAYMENT_EMAIL_MESSAGE,
    PAYMENT_UNAVAILABLE_CONTACT_DRAFT_MESSAGE,
    PAYMENT_UNAVAILABLE_MESSAGE,
)
from bot.states.delivery import DeliveryRequestStates
from models.delivery import (
    DeliveryRequestStatus,
    PaymentAttempt,
)


def make_state() -> SimpleNamespace:
    return SimpleNamespace(
        get_data=AsyncMock(return_value={"delivery_request_id": "delivery-123"}),
        set_state=AsyncMock(),
        clear=AsyncMock(),
    )


def make_request() -> SimpleNamespace:
    return SimpleNamespace(
        reference_code="ARK-7K3F",
        pickup=SimpleNamespace(name="Chapel"),
        dropoff=SimpleNamespace(name="Deborah"),
        price=SimpleNamespace(currency="NGN", amount=Decimal("700.00")),
        status=DeliveryRequestStatus.PENDING_PAYMENT,
    )


def make_repository() -> SimpleNamespace:
    return SimpleNamespace(
        get_pending_for_customer=AsyncMock(return_value=make_request())
    )


@pytest.mark.asyncio
async def test_invalid_email_is_rejected_without_starting_checkout() -> None:
    message = SimpleNamespace(
        text="invalid-email",
        from_user=SimpleNamespace(id=123456789),
        answer=AsyncMock(),
    )
    state = make_state()
    service = SimpleNamespace(
        is_configured=True,
        start_checkout=AsyncMock(),
    )
    repository = make_repository()

    await collect_payment_email_handler(
        message, state, service, repository, owner_telegram_username="tr_ea_su_re"
    )

    message.answer.assert_awaited_once_with(INVALID_PAYMENT_EMAIL_MESSAGE)
    service.start_checkout.assert_not_awaited()
    state.clear.assert_not_awaited()


@pytest.mark.asyncio
async def test_valid_email_returns_hosted_checkout_button() -> None:
    message = SimpleNamespace(
        text="customer@example.com",
        from_user=SimpleNamespace(id=123456789),
        answer=AsyncMock(),
    )
    state = make_state()
    repository = make_repository()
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

    await collect_payment_email_handler(
        message, state, service, repository, owner_telegram_username="tr_ea_su_re"
    )

    service.start_checkout.assert_awaited_once_with("delivery-123", "customer@example.com")
    assert repository.get_pending_for_customer.await_count == 2
    repository.get_pending_for_customer.assert_awaited_with(
        "delivery-123", 123456789
    )
    state.clear.assert_not_awaited()
    state.set_state.assert_awaited_once_with(
        DeliveryRequestStates.awaiting_payment_checkout
    )
    keyboard = message.answer.await_args.kwargs["reply_markup"]
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert buttons[0].url == attempt.checkout_url
    assert buttons[0].text == "Pay Securely with Paystack"
    assert buttons[1].text == "Check payment status"
    assert buttons[1].callback_data == "payment:check:delivery-123"
    assert buttons[2].text == "Cancel request"
    assert buttons[2].callback_data == "payment:cancel:delivery-123"
    checkout_message = message.answer.await_args.args[0]
    assert "ARK-7K3F" in checkout_message
    assert "Chapel" in checkout_message
    assert "Deborah" in checkout_message
    assert "NGN 700.00" in checkout_message
    assert "Payment status: Pending" in checkout_message


@pytest.mark.asyncio
async def test_payment_unavailable_message_clears_pending_email_state() -> None:
    message = SimpleNamespace(
        text="customer@example.com",
        from_user=SimpleNamespace(id=123456789),
        answer=AsyncMock(),
    )
    state = make_state()
    service = SimpleNamespace(
        is_configured=False,
        start_checkout=AsyncMock(),
    )
    repository = make_repository()

    await collect_payment_email_handler(
        message, state, service, repository, owner_telegram_username="tr_ea_su_re"
    )

    unavailable_message = message.answer.await_args.args[0]
    assert "temporarily unavailable" in unavailable_message
    assert "ARK-7K3F" in unavailable_message
    assert "tr_ea_su_re" not in unavailable_message
    assert "@" not in unavailable_message
    assert unavailable_message == PAYMENT_UNAVAILABLE_MESSAGE.format(
        request_code="ARK-7K3F"
    )

    keyboard = message.answer.await_args.kwargs["reply_markup"]
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert buttons[0].text == "Retry payment"
    assert buttons[0].callback_data == "payment:retry:delivery-123"
    assert buttons[1].text == "Contact Arke Express owner"
    contact_url = urlsplit(buttons[1].url)
    assert contact_url.scheme == "https"
    assert contact_url.netloc == "t.me"
    assert contact_url.path == "/tr_ea_su_re"
    assert parse_qs(contact_url.query)["text"] == [
        PAYMENT_UNAVAILABLE_CONTACT_DRAFT_MESSAGE.format(request_code="ARK-7K3F")
    ]

    service.start_checkout.assert_not_awaited()
    state.clear.assert_awaited_once()


def make_callback(data: str) -> SimpleNamespace:
    from unittest.mock import MagicMock

    from aiogram.types import Message

    message = MagicMock(spec=Message)
    message.answer = AsyncMock()
    message.edit_reply_markup = AsyncMock()
    return SimpleNamespace(
        data=data,
        from_user=SimpleNamespace(id=123456789),
        message=message,
        answer=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_pay_now_starts_email_collection_with_cancel_button() -> None:
    callback = make_callback("payment:pay:delivery-123")
    state = SimpleNamespace(
        get_state=AsyncMock(return_value=DeliveryRequestStates.awaiting_payment_choice.state),
        get_data=AsyncMock(return_value={"delivery_request_id": "delivery-123"}),
        update_data=AsyncMock(),
        set_state=AsyncMock(),
    )
    repository = SimpleNamespace(
        get_pending_for_customer=AsyncMock(return_value=make_request())
    )

    await start_payment_email_handler(callback, state, repository)

    repository.get_pending_for_customer.assert_awaited_once_with(
        "delivery-123", 123456789
    )
    state.set_state.assert_awaited_once_with(DeliveryRequestStates.awaiting_payment_email)
    callback.message.edit_reply_markup.assert_awaited_once_with(reply_markup=None)
    callback.message.answer.assert_awaited_once()
    keyboard = callback.message.answer.await_args.kwargs["reply_markup"]
    button = keyboard.inline_keyboard[0][0]
    assert button.text == "Cancel request"
    assert button.callback_data == "payment:cancel:delivery-123"
    prompt = callback.message.answer.await_args.args[0]
    assert callback.message.answer.await_args.kwargs["parse_mode"] is ParseMode.HTML
    assert "<b>Delivery request:</b> ARK-7K3F" in prompt
    assert "<b>Pickup location:</b> Chapel" in prompt
    assert "<b>Drop-off location:</b> Deborah" in prompt
    assert "<b>Delivery fee:</b> NGN 700.00" in prompt
    assert "<b>Payment status:</b> Awaiting payment" in prompt


@pytest.mark.asyncio
async def test_pay_now_rejects_a_stale_or_mismatched_choice() -> None:
    callback = make_callback("payment:pay:delivery-123")
    state = SimpleNamespace(
        get_state=AsyncMock(return_value=DeliveryRequestStates.awaiting_payment_email.state),
        get_data=AsyncMock(return_value={"delivery_request_id": "another-request"}),
        set_state=AsyncMock(),
    )
    repository = SimpleNamespace(get_pending_for_customer=AsyncMock())

    await start_payment_email_handler(callback, state, repository)

    repository.get_pending_for_customer.assert_not_awaited()
    callback.answer.assert_awaited_once()
    assert callback.answer.await_args.kwargs["show_alert"] is True
    callback.message.answer.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "active_state",
    [
        DeliveryRequestStates.awaiting_payment_email.state,
        DeliveryRequestStates.awaiting_payment_checkout.state,
    ],
)
async def test_cancel_request_persists_cancelled_status_and_stops_matching_flow(
    active_state: str,
) -> None:
    callback = make_callback("payment:cancel:delivery-123")
    state = SimpleNamespace(
        get_state=AsyncMock(return_value=active_state),
        get_data=AsyncMock(return_value={"delivery_request_id": "delivery-123"}),
        clear=AsyncMock(),
    )
    repository = SimpleNamespace(
        cancel_pending_for_customer=AsyncMock(
            return_value=SimpleNamespace(reference_code="ARK-7K3F")
        )
    )

    await cancel_pending_delivery_request_handler(callback, state, repository)

    repository.cancel_pending_for_customer.assert_awaited_once_with(
        "delivery-123", 123456789
    )
    state.clear.assert_awaited_once()
    callback.message.edit_reply_markup.assert_awaited_once_with(reply_markup=None)
    assert "ARK-7K3F" in callback.message.answer.await_args.args[0]
    assert "delivery-123" not in callback.message.answer.await_args.args[0]
    callback.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_cancel_request_rejects_non_pending_or_other_customer_requests() -> None:
    callback = make_callback("payment:cancel:delivery-123")
    state = SimpleNamespace(
        get_state=AsyncMock(return_value=DeliveryRequestStates.awaiting_payment_choice.state),
        get_data=AsyncMock(return_value={"delivery_request_id": "delivery-123"}),
        clear=AsyncMock(),
    )
    repository = SimpleNamespace(
        cancel_pending_for_customer=AsyncMock(return_value=None)
    )

    await cancel_pending_delivery_request_handler(callback, state, repository)

    callback.answer.assert_awaited_once()
    assert callback.answer.await_args.kwargs["show_alert"] is True
    callback.message.answer.assert_not_awaited()
    state.clear.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancel_request_rejects_a_stale_payment_prompt() -> None:
    callback = make_callback("payment:cancel:delivery-123")
    state = SimpleNamespace(
        get_state=AsyncMock(return_value=None),
        get_data=AsyncMock(return_value={"delivery_request_id": "delivery-123"}),
        clear=AsyncMock(),
    )
    repository = SimpleNamespace(cancel_pending_for_customer=AsyncMock())

    await cancel_pending_delivery_request_handler(callback, state, repository)

    repository.cancel_pending_for_customer.assert_not_awaited()
    callback.answer.assert_awaited_once()
    assert callback.answer.await_args.kwargs["show_alert"] is True


def test_missing_persisted_price_is_not_fabricated_in_payment_details() -> None:
    request = make_request()
    request.price = None

    details = _payment_request_message_values(request)

    assert details["delivery_fee"] == "Unavailable"


@pytest.mark.asyncio
async def test_cancelled_request_cannot_proceed_to_checkout() -> None:
    message = SimpleNamespace(
        text="customer@example.com",
        from_user=SimpleNamespace(id=123456789),
        answer=AsyncMock(),
    )
    state = make_state()
    repository = SimpleNamespace(
        get_pending_for_customer=AsyncMock(return_value=None)
    )
    service = SimpleNamespace(
        is_configured=True,
        start_checkout=AsyncMock(),
    )

    await collect_payment_email_handler(
        message, state, service, repository, owner_telegram_username="tr_ea_su_re"
    )

    repository.get_pending_for_customer.assert_awaited_once_with(
        "delivery-123", 123456789
    )
    service.start_checkout.assert_not_awaited()
    state.clear.assert_awaited_once()
    assert "no longer awaiting payment" in message.answer.await_args.args[0]
