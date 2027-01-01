"""Behavior tests for the Phase 2 dispatch and fulfillment Telegram handlers."""

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Message

from bot.handlers.admin_dispatch import (
    admin_dispatch_action_handler,
    collect_reassignment_reason_handler,
)
from bot.handlers.courier import (
    collect_courier_inability_reason_handler,
    courier_action_handler,
)
from bot.handlers.customer_delivery_actions import (
    collect_customer_delivery_problem_handler,
    confirm_customer_delivery_handler,
    start_customer_delivery_problem_handler,
)
from bot.messages import (
    ADMIN_DISPATCH_NO_REPLACEMENT,
    ADMIN_DISPATCH_SAME_COURIER,
    ADMIN_REFRESH_BUTTON_LABEL,
)
from bot.states.delivery import AdminStates, CourierStates, CustomerDeliveryStates
from models.delivery import DeliveryRequest, DeliveryRequestStatus, Location, PricingResult
from repositories.delivery_request_repository import InMemoryDeliveryRequestRepository


class FakeUsernameResolver:
    async def resolve_display_username(
        self, telegram_user_id: int, *, fallback_username: str | None = None
    ) -> str:
        usernames = {
            775051: "@customer_one",
            880051: "@courier_alpha",
            880052: "@courier_beta",
        }
        return usernames.get(
            telegram_user_id,
            f"@{fallback_username}" if fallback_username else "Username unavailable",
        )

    async def resolve_display_usernames(self, telegram_user_ids: frozenset[int]) -> dict[int, str]:
        return {
            user_id: await self.resolve_display_username(user_id)
            for user_id in telegram_user_ids
        }


class FakeState:
    def __init__(self, data=None):
        self.data = data or {}
        self.current = None

    async def clear(self):
        self.data = {}
        self.current = None

    async def update_data(self, **kwargs):
        self.data.update(kwargs)

    async def get_data(self):
        return dict(self.data)

    async def set_state(self, state):
        self.current = state


def make_callback(data: str, user_id: int) -> SimpleNamespace:
    message = MagicMock(spec=Message)
    message.answer = AsyncMock()
    message.edit_text = AsyncMock()
    message.edit_reply_markup = AsyncMock()
    return SimpleNamespace(
        data=data,
        id=f"callback-{user_id}-1",
        from_user=SimpleNamespace(id=user_id),
        message=message,
        answer=AsyncMock(),
    )


def make_message(user_id: int, text: str, message_id: int = 30) -> SimpleNamespace:
    return SimpleNamespace(
        from_user=SimpleNamespace(id=user_id),
        chat=SimpleNamespace(id=user_id),
        message_id=message_id,
        text=text,
        answer=AsyncMock(),
    )


async def create_accepted_request(repository: InMemoryDeliveryRequestRepository) -> str:
    saved = await repository.create(
        DeliveryRequest(
            pickup=Location("peter", "Peter"),
            dropoff=Location("lydia", "Lydia"),
            price=PricingResult(Decimal("850.00"), "NGN"),
            customer_telegram_id=775051,
            customer_telegram_username="customer",
            created_at=datetime(2027, 1, 1, tzinfo=UTC),
        )
    )
    await repository.transition_status(
        saved.id, DeliveryRequestStatus.PENDING_PAYMENT, DeliveryRequestStatus.PAID
    )
    assert await repository.accept_paid_request(saved.id, 990051) is not None
    return saved.id


@pytest.mark.asyncio
async def test_admin_assigns_configured_courier_and_starts_delivery():
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    callback = make_callback(f"admin:d:a:{request_id}:880051", 990051)

    await admin_dispatch_action_handler(
        callback,  # type: ignore[arg-type]
        FakeState(),  # type: ignore[arg-type]
        repository,
        frozenset({880051, 880052}),
        FakeUsernameResolver(),
    )

    request = await repository.get(request_id)
    assert request is not None
    assert request.status is DeliveryRequestStatus.IN_PROGRESS
    assert request.assigned_courier_telegram_id == 880051
    assert callback.message.edit_text.await_count == 1
    assert "ARK-" in callback.message.edit_text.await_args.args[0]
    assert "@courier_alpha" in callback.message.edit_text.await_args.args[0]
    assert "880051" not in callback.message.edit_text.await_args.args[0]
    callback.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_admin_reassignment_requires_reason_then_changes_current_courier():
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    await repository.assign_courier(
        request_id, 990051, 880051, idempotency_key="assign-before-reassign"
    )
    state = FakeState()
    start_callback = make_callback(f"admin:d:r:{request_id}", 990051)
    await admin_dispatch_action_handler(
        start_callback,  # type: ignore[arg-type]
        state,  # type: ignore[arg-type]
        repository,
        frozenset({880051, 880052}),
        FakeUsernameResolver(),
    )
    assert state.current is AdminStates.awaiting_reassignment_reason

    reason_message = make_message(990051, "Courier workload changed")
    await collect_reassignment_reason_handler(
        reason_message,  # type: ignore[arg-type]
        state,  # type: ignore[arg-type]
        frozenset({880051, 880052}),
        repository,
        FakeUsernameResolver(),
    )
    assert state.current is AdminStates.awaiting_reassignment_courier
    keyboard = reason_message.answer.await_args.kwargs["reply_markup"]
    assert [row[0].callback_data for row in keyboard.inline_keyboard] == ["admin:d:rt:880052"]
    assert "@courier_beta" in keyboard.inline_keyboard[0][0].text
    assert "880052" not in keyboard.inline_keyboard[0][0].text

    same_callback = make_callback("admin:d:rt:880051", 990051)
    await admin_dispatch_action_handler(
        same_callback,
        state,
        repository,
        frozenset({880051, 880052}),  # type: ignore[arg-type]
        FakeUsernameResolver(),
    )
    same_callback.answer.assert_awaited_once_with(ADMIN_DISPATCH_SAME_COURIER, show_alert=True)
    assert state.current is AdminStates.awaiting_reassignment_courier

    choose_callback = make_callback("admin:d:rt:880052", 990051)
    await admin_dispatch_action_handler(
        choose_callback,  # type: ignore[arg-type]
        state,  # type: ignore[arg-type]
        repository,
        frozenset({880051, 880052}),
        FakeUsernameResolver(),
    )
    current = await repository.get(request_id)
    assert current is not None and current.assigned_courier_telegram_id == 880052
    confirmation = choose_callback.message.answer.await_args.args[0]
    assert "@courier_beta" in confirmation
    assert "880052" not in confirmation
    assert state.current is None


@pytest.mark.asyncio
async def test_reassignment_without_another_courier_leaves_delivery_unchanged():
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    await repository.assign_courier(
        request_id, 990051, 880051, idempotency_key="assign-single-courier"
    )
    state = FakeState()
    callback = make_callback(f"admin:d:r:{request_id}", 990051)
    await admin_dispatch_action_handler(
        callback,
        state,
        repository,
        frozenset({880051}),  # type: ignore[arg-type]
        FakeUsernameResolver(),
    )
    callback.message.answer.assert_awaited_once_with(ADMIN_DISPATCH_NO_REPLACEMENT)
    assert state.current is None
    current = await repository.get(request_id)
    assert current is not None
    assert current.status is DeliveryRequestStatus.IN_PROGRESS
    assert current.assigned_courier_telegram_id == 880051


@pytest.mark.asyncio
async def test_courier_reports_handoff_and_customer_confirms_receipt():
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    await repository.assign_courier(
        request_id, 990051, 880051, idempotency_key="assign-for-handoff"
    )
    courier_callback = make_callback(f"courier:report:{request_id}", 880051)

    await courier_action_handler(
        courier_callback,  # type: ignore[arg-type]
        FakeState(),  # type: ignore[arg-type]
        repository,
        frozenset({990051}),
    )
    request = await repository.get(request_id)
    assert request is not None
    assert request.status is DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION

    customer_callback = make_callback(f"deliveries:confirm:{request_id}", 775051)
    await confirm_customer_delivery_handler(
        customer_callback,  # type: ignore[arg-type]
        repository,
        frozenset({990051}),
    )
    completed = await repository.get(request_id)
    assert completed is not None
    assert completed.status is DeliveryRequestStatus.COMPLETED
    assert completed.completed_at is not None
    assert customer_callback.message.edit_text.await_count == 1


@pytest.mark.asyncio
async def test_courier_and_customer_exception_reports_leave_request_open():
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    await repository.assign_courier(
        request_id, 990051, 880051, idempotency_key="assign-for-exceptions"
    )
    courier_state = FakeState()
    unable_callback = make_callback(f"courier:unable:{request_id}", 880051)
    await courier_action_handler(
        unable_callback,  # type: ignore[arg-type]
        courier_state,  # type: ignore[arg-type]
        repository,
        frozenset({990051}),
    )
    assert courier_state.current is CourierStates.awaiting_inability_reason
    await collect_courier_inability_reason_handler(
        make_message(880051, "Unable to reach the drop-off"),  # type: ignore[arg-type]
        courier_state,  # type: ignore[arg-type]
        repository,
        frozenset({990051}),
    )
    current = await repository.get(request_id)
    assert current is not None and current.status is DeliveryRequestStatus.IN_PROGRESS

    await repository.report_delivery(request_id, 880051, idempotency_key="handoff-before-problem")
    customer_state = FakeState()
    problem_callback = make_callback(f"deliveries:problem:{request_id}", 775051)
    await start_customer_delivery_problem_handler(
        problem_callback,  # type: ignore[arg-type]
        customer_state,  # type: ignore[arg-type]
        repository,
    )
    assert customer_state.current is CustomerDeliveryStates.awaiting_problem_reason
    customer_problem_message = make_message(
        775051, "The package has not been handed over"
    )
    operations_repository = SimpleNamespace(
        create_customer_delivery_support_issue=AsyncMock(
            return_value={"reference_code": "SUP-AB12CD34"}
        )
    )
    await collect_customer_delivery_problem_handler(
        customer_problem_message,  # type: ignore[arg-type]
        customer_state,  # type: ignore[arg-type]
        repository,
        frozenset({990051}),
        operations_repository,
    )
    assert "SUP-AB12CD34" in customer_problem_message.answer.await_args.args[0]
    still_open = await repository.get(request_id)
    assert still_open is not None
    assert still_open.status is DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION


@pytest.mark.asyncio
async def test_customer_can_report_support_issue_for_any_active_owned_delivery():
    request = SimpleNamespace(
        reference_code="ARK-ACT1",
        status=DeliveryRequestStatus.IN_PROGRESS,
    )
    repository = SimpleNamespace(
        get_for_customer=AsyncMock(return_value=request),
        report_customer_delivery_problem=AsyncMock(),
    )
    operations_repository = SimpleNamespace(
        create_customer_delivery_support_issue=AsyncMock(
            return_value={"reference_code": "SUP-AC71B2D3"}
        )
    )
    state = FakeState()
    callback = make_callback("deliveries:problem:active-request", 775051)

    await start_customer_delivery_problem_handler(
        callback,
        state,  # type: ignore[arg-type]
        repository,
    )

    assert state.current is CustomerDeliveryStates.awaiting_problem_reason
    message = make_message(775051, "Courier has not arrived at the pickup point")
    await collect_customer_delivery_problem_handler(
        message,  # type: ignore[arg-type]
        state,  # type: ignore[arg-type]
        repository,
        frozenset({990051}),
        operations_repository,
    )

    operations_repository.create_customer_delivery_support_issue.assert_awaited_once()
    repository.report_customer_delivery_problem.assert_not_awaited()
    acknowledgement = message.answer.await_args.args[0]
    assert "ARK-ACT1" in acknowledgement
    assert "SUP-AC71B2D3" in acknowledgement


@pytest.mark.asyncio
async def test_customer_cannot_confirm_another_customers_delivery():
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    await repository.assign_courier(
        request_id, 990051, 880051, idempotency_key="assign-owner-check"
    )
    await repository.report_delivery(
        request_id, 880051, idempotency_key="handoff-owner-check"
    )
    callback = make_callback(f"deliveries:confirm:{request_id}", 775099)

    await confirm_customer_delivery_handler(
        callback,  # type: ignore[arg-type]
        repository,
        frozenset({990051}),
    )

    callback.message.edit_text.assert_not_awaited()
    assert callback.answer.await_args.kwargs["show_alert"] is True


@pytest.mark.asyncio
async def test_admin_dispatch_details_show_customer_and_courier_usernames_only():
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    await repository.assign_courier(
        request_id,
        990051,
        880051,
        idempotency_key="assign-for-admin-details",
    )
    callback = make_callback(f"admin:d:v:{request_id}:i:0", 990051)

    await admin_dispatch_action_handler(
        callback,  # type: ignore[arg-type]
        FakeState(),  # type: ignore[arg-type]
        repository,
        frozenset({880051, 880052}),
        FakeUsernameResolver(),
    )

    message = callback.message.edit_text.await_args.args[0]
    assert "@customer_one" in message
    assert "@courier_alpha" in message
    assert "775051" not in message
    assert "880051" not in message


@pytest.mark.asyncio
async def test_admin_assignment_keyboard_labels_couriers_with_usernames():
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    callback = make_callback(f"admin:d:v:{request_id}:a:0", 990051)

    await admin_dispatch_action_handler(
        callback,  # type: ignore[arg-type]
        FakeState(),  # type: ignore[arg-type]
        repository,
        frozenset({880051, 880052}),
        FakeUsernameResolver(),
    )

    keyboard = callback.message.edit_text.await_args.kwargs["reply_markup"]
    labels = [row[0].text for row in keyboard.inline_keyboard[:-1]]
    callbacks = [row[0].callback_data for row in keyboard.inline_keyboard[:-1]]
    assert labels == [
        "Assign courier · @courier_alpha",
        "Assign courier · @courier_beta",
    ]
    assert callbacks == [
        f"admin:d:a:{request_id}:880051",
        f"admin:d:a:{request_id}:880052",
    ]
    assert all("8800" not in label for label in labels)


@pytest.mark.parametrize(
    ("request_group", "group_code"),
    [("accepted", "a"), ("in_progress", "i")],
)
@pytest.mark.asyncio
async def test_admin_dispatch_queue_refresh_button_targets_current_view(
    request_group: str,
    group_code: str,
):
    repository = InMemoryDeliveryRequestRepository()
    request_id = await create_accepted_request(repository)
    if request_group == "in_progress":
        await repository.assign_courier(
            request_id,
            990051,
            880051,
            idempotency_key="queue-refresh-button-assignment",
        )
    callback = make_callback(f"admin:d:q:{group_code}:0", 990051)

    await admin_dispatch_action_handler(
        callback,  # type: ignore[arg-type]
        FakeState(),  # type: ignore[arg-type]
        repository,
        frozenset({880051}),
        FakeUsernameResolver(),
    )

    keyboard = callback.message.edit_text.await_args.kwargs["reply_markup"]
    refresh_buttons = [
        button
        for row in keyboard.inline_keyboard
        for button in row
        if button.text == ADMIN_REFRESH_BUTTON_LABEL
    ]
    assert len(refresh_buttons) == 1
    assert refresh_buttons[0].callback_data == f"admin:d:q:{group_code}:0"
    callback.answer.assert_awaited_once()


@pytest.mark.parametrize(
    ("request_group", "group_code"),
    [("accepted", "a"), ("in_progress", "i")],
)
@pytest.mark.asyncio
async def test_admin_dispatch_repeated_state_selection_handles_unchanged_message(
    request_group: str,
    group_code: str,
):
    repository = SimpleNamespace(
        list_admin_dispatch_requests=AsyncMock(
            return_value=SimpleNamespace(requests=(), total=0)
        )
    )
    callback = make_callback(f"admin:d:q:{group_code}:0", 990051)
    callback.message.edit_text.side_effect = TelegramBadRequest(
        method=MagicMock(),
        message="Bad Request: message is not modified",
    )

    await admin_dispatch_action_handler(
        callback,  # type: ignore[arg-type]
        FakeState(),  # type: ignore[arg-type]
        repository,  # type: ignore[arg-type]
        frozenset(),
        FakeUsernameResolver(),  # type: ignore[arg-type]
    )

    repository.list_admin_dispatch_requests.assert_awaited_once_with(
        request_group,
        limit=5,
        offset=0,
    )
    callback.answer.assert_awaited_once_with()


@pytest.mark.asyncio
async def test_admin_dispatch_refresh_fetches_latest_requests_for_current_view():
    repository = InMemoryDeliveryRequestRepository()
    first_request_id = await create_accepted_request(repository)
    first_request = await repository.get(first_request_id)
    assert first_request is not None and first_request.reference_code is not None

    initial_callback = make_callback("admin:d:q:a:0", 990051)
    await admin_dispatch_action_handler(
        initial_callback,  # type: ignore[arg-type]
        FakeState(),  # type: ignore[arg-type]
        repository,
        frozenset({880051}),
        FakeUsernameResolver(),
    )

    second_request_id = await create_accepted_request(repository)
    second_request = await repository.get(second_request_id)
    assert second_request is not None and second_request.reference_code is not None

    refresh_callback = make_callback("admin:d:q:a:0", 990051)
    await admin_dispatch_action_handler(
        refresh_callback,  # type: ignore[arg-type]
        FakeState(),  # type: ignore[arg-type]
        repository,
        frozenset({880051}),
        FakeUsernameResolver(),
    )

    refreshed_text = refresh_callback.message.edit_text.await_args.args[0]
    assert first_request.reference_code in refreshed_text
    assert second_request.reference_code in refreshed_text
    refresh_callback.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_admin_dispatch_queue_active_tab_preserves_current_page_offset():
    repository = SimpleNamespace(
        list_admin_dispatch_requests=AsyncMock(
            return_value=SimpleNamespace(requests=(), total=10)
        )
    )
    callback = make_callback("admin:d:q:a:5", 990051)

    await admin_dispatch_action_handler(
        callback,  # type: ignore[arg-type]
        FakeState(),  # type: ignore[arg-type]
        repository,  # type: ignore[arg-type]
        frozenset(),
        FakeUsernameResolver(),  # type: ignore[arg-type]
    )

    keyboard = callback.message.edit_text.await_args.kwargs["reply_markup"]
    buttons = {
        button.text: button.callback_data
        for row in keyboard.inline_keyboard
        for button in row
    }
    assert buttons["Accepted"] == "admin:d:q:a:5"
    assert buttons["In progress"] == "admin:d:q:i:0"
    assert buttons[ADMIN_REFRESH_BUTTON_LABEL] == "admin:d:q:a:5"
