"""Behavior tests for the Phase 3 admin operations dashboard and issue resolution."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.types import Message

from bot.handlers.admin_operations import (
    admin_operations_action_handler,
    collect_exception_resolution_handler,
)
from bot.messages import ADMIN_OPERATIONS_RESOLUTION_SAVED
from bot.states.delivery import AdminStates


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


def make_callback(data: str, user_id: int = 990051):
    message = MagicMock(spec=Message)
    message.answer = AsyncMock()
    message.edit_text = AsyncMock()
    return SimpleNamespace(
        data=data,
        from_user=SimpleNamespace(id=user_id),
        message=message,
        answer=AsyncMock(),
    )


def make_resolver():
    return SimpleNamespace(
        resolve_display_username=AsyncMock(return_value="@courier_alpha")
    )


@pytest.mark.asyncio
async def test_admin_operations_dashboard_shows_counts_assignments_and_recent_activity():
    callback = make_callback("admin:ops:status:in_progress:0")
    repository = SimpleNamespace(
        get_admin_operations_dashboard=AsyncMock(
            return_value={
                "counts": {
                    "paid": 2,
                    "accepted": 1,
                    "in_progress": 3,
                    "awaiting_customer_confirmation": 4,
                    "completed": 9,
                },
                "total": 1,
                "requests": [
                    {
                        "reference_code": "ARK-AB12",
                        "pickup_location_name": "Chapel",
                        "dropoff_location_name": "Deborah",
                        "payment_status": "success",
                        "assigned_courier_telegram_id": 880051,
                    }
                ],
                "recent_activity": [
                    {
                        "event_type": "courier_assigned",
                        "actor_role": "admin",
                        "request_reference": "ARK-AB12",
                        "reason": "Assigned for dispatch",
                    }
                ],
            }
        )
    )

    await admin_operations_action_handler(
        callback,
        FakeState(),
        repository,
        make_resolver(),
    )

    repository.get_admin_operations_dashboard.assert_awaited_once_with(
        "in_progress", limit=5, offset=0
    )
    rendered = callback.message.edit_text.await_args.args[0]
    assert "Paid: <b>2</b>" in rendered
    assert "Awaiting confirmation: <b>4</b>" in rendered
    assert "ARK-AB12" in rendered
    assert "@courier_alpha" in rendered
    assert "Courier Assigned" in rendered
    callback.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_admin_can_open_exception_details_and_begin_resolution():
    issue = {
        "id": "issue-1",
        "reference_code": "SUP-AB12CD34",
        "issue_type": "customer_delivery_problem",
        "description": "Customer says the item was not received.",
        "status": "open",
        "request_reference_code": "ARK-AB12",
        "pickup_location_name": "Chapel",
        "dropoff_location_name": "Deborah",
        "delivery_status": "awaiting_customer_confirmation",
        "resolution": None,
    }
    repository = SimpleNamespace(
        get_admin_delivery_support_issue=AsyncMock(return_value=issue)
    )
    state = FakeState()
    callback = make_callback("admin:ops:issue:issue-1")

    await admin_operations_action_handler(
        callback,
        state,
        repository,
        make_resolver(),
    )

    rendered = callback.message.edit_text.await_args.args[0]
    assert "SUP-AB12CD34" in rendered
    assert "ARK-AB12" in rendered
    assert "Customer says the item was not received." in rendered

    resolve_callback = make_callback("admin:ops:resolve:issue-1")
    await admin_operations_action_handler(
        resolve_callback,
        state,
        repository,
        make_resolver(),
    )
    assert state.current is AdminStates.awaiting_exception_resolution
    assert state.data["support_issue_id"] == "issue-1"
    assert "does not change delivery status" in (
        resolve_callback.message.answer.await_args.args[0]
    )


@pytest.mark.asyncio
async def test_resolution_is_persisted_with_idempotency_and_communicates_acknowledgement():
    state = FakeState({
        "support_issue_id": "issue-1",
        "support_issue_reference": "SUP-AB12CD34",
    })
    repository = SimpleNamespace(resolve_delivery_support_issue=AsyncMock(return_value=True))
    message = SimpleNamespace(
        text="Operations called the customer and arranged a supervised handoff.",
        from_user=SimpleNamespace(id=990051),
        chat=SimpleNamespace(id=990051),
        message_id=75,
        answer=AsyncMock(),
    )

    await collect_exception_resolution_handler(message, state, repository)

    repository.resolve_delivery_support_issue.assert_awaited_once_with(
        "issue-1",
        990051,
        "Operations called the customer and arranged a supervised handoff.",
        idempotency_key="telegram:admin:990051:990051:75",
    )
    assert state.current is None
    assert "SUP-AB12CD34" in message.answer.await_args.args[0]
    assert "delivery status was not changed" in message.answer.await_args.args[0]


@pytest.mark.asyncio
async def test_resolution_rejects_short_text_without_persisting():
    state = FakeState({"support_issue_id": "issue-1"})
    repository = SimpleNamespace(resolve_delivery_support_issue=AsyncMock())
    message = SimpleNamespace(
        text="No",
        from_user=SimpleNamespace(id=990051),
        chat=SimpleNamespace(id=990051),
        message_id=76,
        answer=AsyncMock(),
    )

    await collect_exception_resolution_handler(message, state, repository)

    repository.resolve_delivery_support_issue.assert_not_awaited()
    message.answer.assert_awaited_once()
