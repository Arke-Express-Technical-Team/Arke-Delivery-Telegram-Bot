"""Telegram handlers for the delivery-request conversation."""

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.messages import (
    DROPOFF_SELECTION_PENDING_MESSAGE,
    INVALID_LOCATION_MESSAGE,
    OTHER_PICKUP_MESSAGE,
    PICKUP_PROMPT,
    STALE_SELECTION_MESSAGE,
)
from models.delivery import Location
from services.contracts import LocationProvider
from services.validation import InvalidLocationError, resolve_location

router = Router(name="delivery")


class DeliveryRequestStates(StatesGroup):
    """Conversation states for a customer delivery request."""

    awaiting_pickup = State()


def build_pickup_keyboard(locations: list[Location]) -> InlineKeyboardMarkup:
    """Build selectable pickup buttons from the provider's current catalogue."""
    rows = [
        [InlineKeyboardButton(text=location.name, callback_data=f"pickup:{location.id}")]
        for location in locations
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.callback_query(F.data == "delivery:start")
async def start_delivery_handler(
    callback: CallbackQuery,
    state: FSMContext,
    location_provider: LocationProvider,
) -> None:
    """Begin the flow and render the current provider-backed pickup options."""
    locations = await location_provider.list_locations()
    if not locations:
        await callback.answer("Pickup locations are currently unavailable.", show_alert=True)
        return

    await state.set_state(DeliveryRequestStates.awaiting_pickup)
    if isinstance(callback.message, Message):
        await callback.message.answer(
            PICKUP_PROMPT,
            reply_markup=build_pickup_keyboard(locations),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("pickup:"))
async def select_pickup_handler(
    callback: CallbackQuery,
    state: FSMContext,
    location_provider: LocationProvider,
) -> None:
    """Validate a pickup callback and stop until drop-off approval is available."""
    if await state.get_state() != DeliveryRequestStates.awaiting_pickup.state:
        await callback.answer(STALE_SELECTION_MESSAGE, show_alert=True)
        return

    location_id = callback.data.removeprefix("pickup:")
    try:
        pickup = await resolve_location(location_provider, location_id)
    except InvalidLocationError:
        await callback.answer(INVALID_LOCATION_MESSAGE, show_alert=True)
        return

    if pickup.requires_manual_arrangement:
        await state.clear()
        if isinstance(callback.message, Message):
            await callback.message.answer(OTHER_PICKUP_MESSAGE)
        await callback.answer()
        return

    await state.clear()
    if isinstance(callback.message, Message):
        await callback.message.answer(
            f"Pickup selected: {pickup.name}.\n\n"
            f"{DROPOFF_SELECTION_PENDING_MESSAGE}"
        )
    await callback.answer()
