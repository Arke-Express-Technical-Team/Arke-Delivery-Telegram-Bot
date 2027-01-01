"""Tests for customer delivery lists, details and repeat-request behavior."""

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.types import Message

from bot.handlers.customer_deliveries import (
    _build_delivery_list,
    _format_delivery_details,
    customer_delivery_details_handler,
    open_customer_deliveries_handler,
    repeat_customer_delivery_handler,
)
from bot.keyboards.customer_deliveries import build_customer_delivery_detail_keyboard
from bot.messages import CUSTOMER_DELIVERY_NOT_FOUND_MESSAGE
from bot.states.delivery import DeliveryRequestStates
from models.delivery import (
    CustomerDeliveryRequest,
    CustomerDeliveryRequestPage,
    DeliveryRequest,
    DeliveryRequestStatus,
    Location,
    LocationCategory,
    PaymentStatus,
    PricingResult,
)
from repositories.delivery_request_repository import InMemoryDeliveryRequestRepository
from services.delivery_service import DeliveryService
from services.location_service import LocationService
from services.pricing_service import PricingService


def make_customer_request(
    *,
    request_id: str = "request-123",
    status: DeliveryRequestStatus = DeliveryRequestStatus.IN_PROGRESS,
) -> CustomerDeliveryRequest:
    return CustomerDeliveryRequest(
        id=request_id,
        reference_code="ARK-AB12",
        pickup=Location("chapel", "Chapel", LocationCategory.OTHER),
        dropoff=Location("deborah", "Deborah", LocationCategory.FEMALE_HALL),
        price=PricingResult(Decimal("700.00"), "NGN"),
        status=status,
        payment_status=PaymentStatus.SUCCESS,
        created_at=datetime(2027, 1, 1, tzinfo=UTC),
        paid_at=datetime(2027, 1, 1, 0, 1, tzinfo=UTC),
        accepted_at=datetime(2027, 1, 1, 0, 2, tzinfo=UTC),
        in_progress_at=datetime(2027, 1, 1, 0, 3, tzinfo=UTC),
        assigned_at=datetime(2027, 1, 1, 0, 2, 30, tzinfo=UTC),
    )


def make_callback(data: str, *, customer_id: int = 123456789) -> SimpleNamespace:
    message = MagicMock(spec=Message)
    message.answer = AsyncMock()
    message.edit_text = AsyncMock()
    return SimpleNamespace(
        data=data,
        from_user=SimpleNamespace(id=customer_id),
        message=message,
        answer=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_open_deliveries_lists_only_the_customer_active_requests():
    callback = make_callback("deliveries:open")
    repository = InMemoryDeliveryRequestRepository()
    await repository.create(
        DeliveryRequest(
            pickup=Location("chapel", "Chapel"),
            dropoff=Location("deborah", "Deborah"),
            price=PricingResult(Decimal("700.00")),
            customer_telegram_id=123456789,
        )
    )
    await repository.create(
        DeliveryRequest(
            pickup=Location("chapel", "Chapel"),
            dropoff=Location("joshua", "Joshua"),
            price=PricingResult(Decimal("850.00")),
            customer_telegram_id=987654321,
        )
    )

    await open_customer_deliveries_handler(callback, repository)

    body = callback.message.edit_text.await_args.args[0]
    assert "My active deliveries" in body
    assert "ARK-" in body
    assert "Joshua" not in body
    keyboard = callback.message.edit_text.await_args.kwargs["reply_markup"]
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert any(button.callback_data == "delivery:start" for button in buttons)
    callback.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_empty_active_list_shows_empty_state_and_start_action():
    callback = make_callback("deliveries:open")
    repository = InMemoryDeliveryRequestRepository()

    await open_customer_deliveries_handler(callback, repository)

    body = callback.message.edit_text.await_args.args[0]
    keyboard = callback.message.edit_text.await_args.kwargs["reply_markup"]
    buttons = [button for row in keyboard.inline_keyboard for button in row]

    assert "You do not have any active delivery requests." in body
    assert any(button.callback_data == "delivery:start" for button in buttons)
    callback.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_details_handler_rejects_request_owned_by_another_customer():
    callback = make_callback("deliveries:view:request-123:active:0")
    repository = SimpleNamespace(get_for_customer=AsyncMock(return_value=None))

    await customer_delivery_details_handler(
        callback,
        repository,
        owner_telegram_username="tr_ea_su_re",
    )

    callback.answer.assert_awaited_once_with(
        CUSTOMER_DELIVERY_NOT_FOUND_MESSAGE,
        show_alert=True,
    )
    callback.message.edit_text.assert_not_awaited()


def test_customer_details_include_payment_state_and_lifecycle_timestamps():
    details = _format_delivery_details(make_customer_request())

    assert "ARK-AB12" in details
    assert "NGN 700.00" in details
    assert "Successful" in details
    assert "In progress" in details
    assert "01 Jan 2027" in details
    assert "Courier assigned:" in details
    assert "Delivery reported:" in details
    assert "Completed:" in details


def test_customer_detail_keyboard_exposes_only_state_relevant_actions():
    pending = make_customer_request(status=DeliveryRequestStatus.PENDING_PAYMENT)
    completed = make_customer_request(status=DeliveryRequestStatus.COMPLETED)

    pending_keyboard = build_customer_delivery_detail_keyboard(
        pending,
        request_group="active",
        offset=0,
        owner_telegram_username="tr_ea_su_re",
    )
    completed_keyboard = build_customer_delivery_detail_keyboard(
        completed,
        request_group="history",
        offset=0,
        owner_telegram_username="tr_ea_su_re",
    )
    pending_buttons = [button for row in pending_keyboard.inline_keyboard for button in row]
    completed_buttons = [button for row in completed_keyboard.inline_keyboard for button in row]
    assert not any(
        button.callback_data == "deliveries:problem:request-123"
        for button in completed_buttons
    )

    assert any(button.callback_data == "payment:resume:request-123" for button in pending_buttons)
    assert any(
        button.callback_data == "deliveries:problem:request-123"
        for button in pending_buttons
    )
    assert any(
        button.callback_data == "deliveries:repeat:request-123"
        for button in completed_buttons
    )


@pytest.mark.asyncio
async def test_repeat_delivery_reprepares_route_with_current_pricing():
    callback = make_callback("deliveries:repeat:request-123")
    previous = make_customer_request(status=DeliveryRequestStatus.COMPLETED)
    repository = SimpleNamespace(get_for_customer=AsyncMock(return_value=previous))
    state = SimpleNamespace(
        clear=AsyncMock(),
        update_data=AsyncMock(),
        set_state=AsyncMock(),
    )

    await repeat_customer_delivery_handler(
        callback,
        state,
        repository,
        LocationService(),
        DeliveryService(PricingService()),
    )

    state.update_data.assert_awaited_once_with(
        pickup_id="chapel",
        dropoff_id="deborah",
    )
    state.set_state.assert_awaited_once_with(DeliveryRequestStates.awaiting_confirmation)
    callback.message.answer.assert_awaited_once()
    assert "NGN 800.00" in callback.message.answer.await_args.args[0]
    callback.answer.assert_awaited_once()


def test_history_shows_separate_totals_and_preserves_delivery_details():
    request = make_customer_request(status=DeliveryRequestStatus.CANCELLED)
    page = CustomerDeliveryRequestPage(
        requests=(request,), total=7, completed_count=2, cancelled_count=5
    )

    body, _ = _build_delivery_list(page, request_group="history", offset=0)

    assert "Completed: 2" in body
    assert "Cancelled: 5" in body
    assert "Chapel → Deborah" in body
    assert "Status: Cancelled" in body
    assert "Payment: Successful" in body
    assert "Fee: NGN 700.00" in body
