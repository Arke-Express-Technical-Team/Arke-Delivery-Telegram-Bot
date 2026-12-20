"""Tests for the provider-backed Telegram pickup conversation."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.types import Message

from bot.handlers.delivery import (
    DeliveryRequestStates,
    build_pickup_keyboard,
    select_pickup_handler,
    start_delivery_handler,
)
from bot.messages import (
    DROPOFF_SELECTION_PENDING_MESSAGE,
    INVALID_LOCATION_MESSAGE,
    OTHER_PICKUP_MESSAGE,
    STALE_SELECTION_MESSAGE,
)
from services.location_service import LocationService


@pytest.mark.asyncio
async def test_pickup_keyboard_contains_all_provider_locations() -> None:
    provider = LocationService()
    locations = await provider.list_locations()

    keyboard = build_pickup_keyboard(locations)
    buttons = [button for row in keyboard.inline_keyboard for button in row]

    assert len(buttons) == len(locations) == 14
    assert {button.callback_data for button in buttons} == {
        f"pickup:{location.id}" for location in locations
    }
    assert {button.text for button in buttons} == {
        location.name for location in locations
    }


@pytest.mark.asyncio
async def test_start_handler_sets_pickup_state_and_renders_provider_locations() -> None:
    provider = LocationService()
    message = MagicMock(spec=Message)
    message.answer = AsyncMock()
    callback = SimpleNamespace(message=message, answer=AsyncMock())
    state = SimpleNamespace(set_state=AsyncMock())

    await start_delivery_handler(callback, state, provider)

    state.set_state.assert_awaited_once_with(DeliveryRequestStates.awaiting_pickup)
    message.answer.assert_awaited_once()
    keyboard = message.answer.await_args.kwargs["reply_markup"]
    assert sum(len(row) for row in keyboard.inline_keyboard) == 14
    callback.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_selecting_other_shows_handoff_and_clears_state() -> None:
    message = MagicMock(spec=Message)
    message.answer = AsyncMock()
    callback = SimpleNamespace(
        data="pickup:other",
        message=message,
        answer=AsyncMock(),
    )
    state = SimpleNamespace(
        get_state=AsyncMock(return_value=DeliveryRequestStates.awaiting_pickup.state),
        clear=AsyncMock(),
    )

    await select_pickup_handler(callback, state, LocationService())

    message.answer.assert_awaited_once_with(OTHER_PICKUP_MESSAGE)
    state.clear.assert_awaited_once()
    callback.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_normal_pickup_stops_because_dropoff_catalogue_is_pending() -> None:
    message = MagicMock(spec=Message)
    message.answer = AsyncMock()
    callback = SimpleNamespace(
        data="pickup:chapel",
        message=message,
        answer=AsyncMock(),
    )
    state = SimpleNamespace(
        get_state=AsyncMock(return_value=DeliveryRequestStates.awaiting_pickup.state),
        clear=AsyncMock(),
    )

    await select_pickup_handler(callback, state, LocationService())

    response = message.answer.await_args.args[0]
    assert "Pickup selected: Chapel." in response
    assert DROPOFF_SELECTION_PENDING_MESSAGE in response
    state.clear.assert_awaited_once()
    callback.answer.assert_awaited_once()


@pytest.mark.asyncio
async def test_unknown_pickup_callback_is_rejected_without_clearing_flow() -> None:
    callback = SimpleNamespace(
        data="pickup:not-approved",
        message=None,
        answer=AsyncMock(),
    )
    state = SimpleNamespace(
        get_state=AsyncMock(return_value=DeliveryRequestStates.awaiting_pickup.state),
        clear=AsyncMock(),
    )

    await select_pickup_handler(callback, state, LocationService())

    callback.answer.assert_awaited_once_with(INVALID_LOCATION_MESSAGE, show_alert=True)
    state.clear.assert_not_awaited()


@pytest.mark.asyncio
async def test_stale_pickup_callback_is_rejected() -> None:
    callback = SimpleNamespace(
        data="pickup:chapel",
        message=None,
        answer=AsyncMock(),
    )
    state = SimpleNamespace(get_state=AsyncMock(return_value=None), clear=AsyncMock())

    await select_pickup_handler(callback, state, LocationService())

    callback.answer.assert_awaited_once_with(STALE_SELECTION_MESSAGE, show_alert=True)
    state.clear.assert_not_awaited()
