"""Tests for authorized paid-request dashboard interactions."""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import EditMessageText
from aiogram.types import Message

from bot.handlers.admin import (
    admin_action_handler,
    build_admin_dashboard,
    format_admin_request_details,
    reject_unauthorized_admin_callback,
)
from bot.keyboards.admin import build_admin_back_to_dashboard_keyboard
from bot.messages import (
    ADMIN_REQUEST_ALREADY_HANDLED_ALERT,
    ADMIN_REQUEST_ALREADY_HANDLED_MESSAGE,
)
from models.delivery import (
    AdminDeliveryRequest,
    DeliveryRequestStatus,
    Location,
    LocationCategory,
    PaidDeliveryRequestPage,
    PaymentStatus,
    PricingResult,
)


def make_username_resolver() -> SimpleNamespace:
    return SimpleNamespace(
        resolve_display_username=AsyncMock(return_value="@sample_customer")
    )


def make_paid_request() -> AdminDeliveryRequest:
    return AdminDeliveryRequest(
        id="5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1",
        reference_code="ARK-AB12",
        customer_telegram_id=123456789,
        customer_telegram_username="sample_customer",
        pickup=Location("peter", "Peter", LocationCategory.MALE_HALL),
        dropoff=Location("lydia", "Lydia", LocationCategory.FEMALE_HALL),
        price=PricingResult(Decimal("850.00"), "NGN"),
        status=DeliveryRequestStatus.PAID,
        payment_status=PaymentStatus.SUCCESS,
        created_at=datetime(2026, 12, 30, 10, 30, tzinfo=UTC),
    )


@pytest.mark.asyncio
async def test_refresh_ignores_unchanged_telegram_message() -> None:
    message = MagicMock(spec=Message)
    message.edit_text = AsyncMock(
        side_effect=TelegramBadRequest(
            method=EditMessageText(text="dashboard"),
            message="Bad Request: message is not modified",
        )
    )
    callback = SimpleNamespace(data="admin:page:0", message=message, answer=AsyncMock())
    repository = SimpleNamespace(
        list_paid_for_review=AsyncMock(
            return_value=PaidDeliveryRequestPage(requests=(make_paid_request(),), total=1)
        )
    )

    await admin_action_handler(callback, repository, make_username_resolver())

    repository.list_paid_for_review.assert_awaited_once_with(limit=5, offset=0)
    callback.answer.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_refresh_renders_latest_requests_and_repositions_empty_page() -> None:
    first = make_paid_request()
    second = replace(first, id="second", reference_code="ARK-CD34")
    message = MagicMock(spec=Message)
    message.edit_text = AsyncMock()
    callback = SimpleNamespace(data="admin:page:5", message=message, answer=AsyncMock())
    repository = SimpleNamespace(
        list_paid_for_review=AsyncMock(side_effect=[
            PaidDeliveryRequestPage(requests=(), total=2),
            PaidDeliveryRequestPage(requests=(first, second), total=2),
            PaidDeliveryRequestPage(requests=(), total=0),
        ])
    )

    await admin_action_handler(callback, repository, make_username_resolver())
    assert "2 pending" in message.edit_text.await_args.args[0]
    assert "ARK-CD34" in message.edit_text.await_args.args[0]
    repository.list_paid_for_review.assert_awaited_with(limit=5, offset=0)

    await admin_action_handler(callback, repository, make_username_resolver())
    assert "0 pending" in message.edit_text.await_args.args[0]
    keyboard = message.edit_text.await_args.kwargs["reply_markup"]
    assert keyboard.inline_keyboard[-2][0].callback_data == "admin:page:0"
    assert keyboard.inline_keyboard[-1][0].callback_data == "admin:ops:home"


def test_dashboard_renders_paid_requests_and_pagination_controls() -> None:
    first = make_paid_request()
    page_requests = (
        first,
        replace(first, id="another-1", reference_code="ARK-CD34"),
        replace(first, id="another-2", reference_code="ARK-EF56"),
        replace(first, id="another-3", reference_code="ARK-GH78"),
        replace(first, id="another-4", reference_code="ARK-JK90"),
    )
    page = PaidDeliveryRequestPage(requests=page_requests, total=12)

    message, keyboard = build_admin_dashboard(page, offset=5)

    assert "Arke Express Admin" in message
    assert "12 pending" in message
    assert "ARK-AB12" in message
    assert "Peter → Lydia" in message
    assert "NGN 850.00" in message
    buttons = [button for row in keyboard.inline_keyboard for button in row]
    assert any(button.callback_data == f"admin:view:{first.id}:5" for button in buttons)
    assert any(button.callback_data == "admin:page:0" for button in buttons)
    assert any(button.callback_data == "admin:page:10" for button in buttons)


def test_request_details_include_customer_payment_and_creation_information() -> None:
    message = format_admin_request_details(
        make_paid_request(),
        customer_username="@sample_customer",
    )

    assert "Delivery request: ARK-AB12" in message
    assert "<b>Paid</b> · Awaiting review" in message
    assert "@sample_customer" in message
    assert "123456789" not in message
    assert "Peter" in message
    assert "Lydia" in message
    assert "NGN 850.00" in message
    assert "Success" in message
    assert "30 Dec 2026, 11:30 AM WAT" in message


@pytest.mark.asyncio
async def test_admin_can_open_only_a_repository_returned_paid_request() -> None:
    request = make_paid_request()
    callback_message = MagicMock(spec=Message)
    callback_message.edit_text = AsyncMock()
    callback = SimpleNamespace(
        data=f"admin:view:{request.id}:5",
        from_user=SimpleNamespace(id=123456789),
        message=callback_message,
        answer=AsyncMock(),
    )
    repository = SimpleNamespace(
        get_paid_for_review=AsyncMock(return_value=request),
    )

    await admin_action_handler(callback, repository, make_username_resolver())

    repository.get_paid_for_review.assert_awaited_once_with(request.id)
    callback_message.edit_text.assert_awaited_once()
    assert "ARK-AB12" in callback_message.edit_text.await_args.args[0]
    assert callback_message.edit_text.await_args.kwargs["parse_mode"] == "HTML"
    keyboard = callback_message.edit_text.await_args.kwargs["reply_markup"]
    assert keyboard.inline_keyboard[0][0].callback_data == f"admin:accept:{request.id}"
    assert keyboard.inline_keyboard[1][0].callback_data == "admin:page:5"
    callback.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_admin_acceptance_uses_the_numeric_admin_id_and_confirms_result() -> None:
    accepted = replace(
        make_paid_request(),
        status=DeliveryRequestStatus.ACCEPTED,
    )
    callback_message = MagicMock(spec=Message)
    callback_message.edit_text = AsyncMock()
    callback = SimpleNamespace(
        data=f"admin:accept:{accepted.id}",
        from_user=SimpleNamespace(id=987654321),
        message=callback_message,
        answer=AsyncMock(),
    )
    repository = SimpleNamespace(
        accept_paid_request=AsyncMock(return_value=accepted),
    )

    await admin_action_handler(callback, repository, make_username_resolver())

    repository.accept_paid_request.assert_awaited_once_with(
        accepted.id,
        987654321,
    )
    assert "ARK-AB12" in callback_message.edit_text.await_args.args[0]
    callback.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_admin_callback_is_rejected_when_request_is_not_paid_any_more() -> None:
    callback = SimpleNamespace(answer=AsyncMock())
    repository = SimpleNamespace(get_paid_for_review=AsyncMock(return_value=None))

    await admin_action_handler(
        SimpleNamespace(
            data="admin:view:unpaid-request",
            from_user=SimpleNamespace(id=123456789),
            message=None,
            answer=callback.answer,
        ),
        repository,
        make_username_resolver(),
    )

    callback.answer.assert_awaited_once()
    assert callback.answer.await_args.kwargs["show_alert"] is True
    repository.get_paid_for_review.assert_awaited_once_with("unpaid-request")


@pytest.mark.asyncio
async def test_non_admin_callback_receives_an_access_denied_alert() -> None:
    callback = SimpleNamespace(answer=AsyncMock())

    await reject_unauthorized_admin_callback(callback)

    callback.answer.assert_awaited_once()
    assert callback.answer.await_args.kwargs["show_alert"] is True
    assert "not authorized" in callback.answer.await_args.args[0].lower()


@pytest.mark.asyncio
async def test_second_admin_cannot_accept_a_request_already_claimed_by_another_admin(
) -> None:
    callback_message = MagicMock(spec=Message)
    callback_message.edit_text = AsyncMock()
    callback = SimpleNamespace(
        data="admin:accept:5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1",
        from_user=SimpleNamespace(id=987654321),
        message=callback_message,
        answer=AsyncMock(),
    )
    repository = SimpleNamespace(
        accept_paid_request=AsyncMock(return_value=None),
    )

    await admin_action_handler(callback, repository, make_username_resolver())

    repository.accept_paid_request.assert_awaited_once_with(
        "5d4f4f6e-4b9f-4f68-a62f-54f4e6a5b0e1",
        987654321,
    )
    callback.answer.assert_awaited_once_with(
        ADMIN_REQUEST_ALREADY_HANDLED_ALERT,
        show_alert=True,
    )
    callback_message.edit_text.assert_awaited_once_with(
        ADMIN_REQUEST_ALREADY_HANDLED_MESSAGE,
        reply_markup=build_admin_back_to_dashboard_keyboard(),
    )


@pytest.mark.asyncio
async def test_same_admin_retry_receives_idempotent_acceptance_success() -> None:
    accepted = replace(
        make_paid_request(),
        status=DeliveryRequestStatus.ACCEPTED,
    )
    callback_message = MagicMock(spec=Message)
    callback_message.edit_text = AsyncMock()
    callback = SimpleNamespace(
        data=f"admin:accept:{accepted.id}",
        from_user=SimpleNamespace(id=987654321),
        message=callback_message,
        answer=AsyncMock(),
    )
    repository = SimpleNamespace(
        accept_paid_request=AsyncMock(return_value=accepted),
    )

    await admin_action_handler(callback, repository, make_username_resolver())

    repository.accept_paid_request.assert_awaited_once_with(
        accepted.id,
        987654321,
    )
    assert "ARK-AB12" in callback_message.edit_text.await_args.args[0]
    callback.answer.assert_awaited_once()
