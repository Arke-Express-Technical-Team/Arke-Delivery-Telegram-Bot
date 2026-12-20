"""Telegram handlers for the complete delivery-request conversation."""

import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from bot.messages import (
    CHANGE_DROPOFF_BUTTON_LABEL,
    CHANGE_PICKUP_BUTTON_LABEL,
    CONFIRM_REQUEST_BUTTON_LABEL,
    DELIVERY_REQUEST_SAVE_FAILURE_MESSAGE,
    DROPOFF_BUTTON_LABEL_TEMPLATE,
    DROPOFF_PROMPT,
    INVALID_LOCATION_MESSAGE,
    NO_PRICED_DROPOFFS_MESSAGE,
    OTHER_PICKUP_MESSAGE,
    PICKUP_LOCATIONS_UNAVAILABLE_MESSAGE,
    PICKUP_PROMPT,
    REVIEW_PROMPT,
    REVIEW_SUMMARY_TEMPLATE,
    SAME_LOCATION_MESSAGE,
    SAVE_SUCCESS_MESSAGE,
    SELECTED_PICKUP_LINE_TEMPLATE,
    STALE_SELECTION_MESSAGE,
    UNPRICED_ROUTE_MESSAGE,
    format_message,
)
from models.delivery import (
    DeliveryRequest,
    Location,
    ManualArrangementRequiredError,
)
from repositories.delivery_request_repository import DeliveryRequestSaveError
from services.contracts import DeliveryRequestRepository, LocationProvider
from services.delivery_service import DeliveryService
from services.validation import InvalidLocationError, resolve_location

logger = logging.getLogger(__name__)
router = Router(name="delivery")


class DeliveryRequestStates(StatesGroup):
    """Conversation states for a customer delivery request."""

    awaiting_pickup = State()
    awaiting_dropoff = State()
    awaiting_confirmation = State()


def build_pickup_keyboard(locations: list[Location]) -> InlineKeyboardMarkup:
    """Build selectable pickup buttons from the provider's current catalogue."""
    return _build_location_keyboard(locations, callback_prefix="pickup")


def build_dropoff_keyboard(requests: list[DeliveryRequest]) -> InlineKeyboardMarkup:
    """Build drop-off buttons showing each destination's prepared delivery price."""
    rows = [
        [
            InlineKeyboardButton(
                text=format_message(
                    DROPOFF_BUTTON_LABEL_TEMPLATE,
                    location_name=request.dropoff.name,
                    currency=request.price.currency,
                    amount=request.price.amount,
                ),
                callback_data=f"dropoff:{request.dropoff.id}",
            )
        ]
        for request in requests
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _build_location_keyboard(
    locations: list[Location],
    callback_prefix: str,
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=location.name,
                callback_data=f"{callback_prefix}:{location.id}",
            )
        ]
        for location in locations
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_review_keyboard() -> InlineKeyboardMarkup:
    """Build confirmation and navigation controls for the request summary."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=CONFIRM_REQUEST_BUTTON_LABEL,
                    callback_data="delivery:confirm",
                )
            ],
            [
                InlineKeyboardButton(
                    text=CHANGE_PICKUP_BUTTON_LABEL,
                    callback_data="delivery:change_pickup",
                ),
                InlineKeyboardButton(
                    text=CHANGE_DROPOFF_BUTTON_LABEL,
                    callback_data="delivery:change_dropoff",
                ),
            ],
        ]
    )


async def get_priced_dropoffs(
    pickup: Location,
    location_provider: LocationProvider,
    delivery_service: DeliveryService,
) -> list[DeliveryRequest]:
    """Return prepared, priced requests for every eligible provider drop-off."""
    available: list[DeliveryRequest] = []
    for location in await location_provider.list_locations():
        if location.id == pickup.id or location.requires_manual_arrangement:
            continue
        try:
            prepared = await delivery_service.prepare_request(pickup, location)
        except ManualArrangementRequiredError:
            continue
        if prepared is not None:
            available.append(prepared)
    return available


async def _resolve_request(
    state: FSMContext,
    location_provider: LocationProvider,
    delivery_service: DeliveryService,
) -> DeliveryRequest | None:
    """Re-resolve both selections and prepare a fresh request before review or save."""
    data = await state.get_data()
    pickup_id = data.get("pickup_id")
    dropoff_id = data.get("dropoff_id")
    if not pickup_id or not dropoff_id:
        return None

    pickup = await resolve_location(location_provider, pickup_id)
    dropoff = await resolve_location(location_provider, dropoff_id)
    return await delivery_service.prepare_request(pickup, dropoff)


@router.callback_query(F.data == "delivery:start")
async def start_delivery_handler(
    callback: CallbackQuery,
    state: FSMContext,
    location_provider: LocationProvider,
) -> None:
    """Begin the flow and render the provider-backed pickup options."""
    locations = await location_provider.list_locations()
    if not locations:
        await callback.answer(PICKUP_LOCATIONS_UNAVAILABLE_MESSAGE, show_alert=True)
        return

    await state.clear()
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
    delivery_service: DeliveryService,
) -> None:
    """Validate the pickup, then show only drop-off locations with configured prices."""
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

    dropoffs = await get_priced_dropoffs(pickup, location_provider, delivery_service)
    if not dropoffs:
        await state.clear()
        if isinstance(callback.message, Message):
            await callback.message.answer(NO_PRICED_DROPOFFS_MESSAGE)
        await callback.answer()
        return

    await state.update_data(pickup_id=pickup.id, dropoff_id=None)
    await state.set_state(DeliveryRequestStates.awaiting_dropoff)
    if isinstance(callback.message, Message):
        await callback.message.answer(
            (
                f"{DROPOFF_PROMPT}\n\n"
                f"{format_message(SELECTED_PICKUP_LINE_TEMPLATE, pickup_name=pickup.name)}"
            ),
            reply_markup=build_dropoff_keyboard(dropoffs),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("dropoff:"))
async def select_dropoff_handler(
    callback: CallbackQuery,
    state: FSMContext,
    location_provider: LocationProvider,
    delivery_service: DeliveryService,
) -> None:
    """Validate the destination, prepare its price, and present a review summary."""
    if await state.get_state() != DeliveryRequestStates.awaiting_dropoff.state:
        await callback.answer(STALE_SELECTION_MESSAGE, show_alert=True)
        return

    data = await state.get_data()
    pickup_id = data.get("pickup_id")
    if not pickup_id:
        await callback.answer(STALE_SELECTION_MESSAGE, show_alert=True)
        return

    dropoff_id = callback.data.removeprefix("dropoff:")
    try:
        pickup = await resolve_location(location_provider, pickup_id)
        dropoff = await resolve_location(location_provider, dropoff_id)
        if pickup.id == dropoff.id:
            await callback.answer(SAME_LOCATION_MESSAGE, show_alert=True)
            return
        request = await delivery_service.prepare_request(pickup, dropoff)
    except InvalidLocationError:
        await callback.answer(INVALID_LOCATION_MESSAGE, show_alert=True)
        return
    except ManualArrangementRequiredError:
        await callback.answer(INVALID_LOCATION_MESSAGE, show_alert=True)
        return

    if request is None:
        dropoffs = await get_priced_dropoffs(pickup, location_provider, delivery_service)
        if isinstance(callback.message, Message):
            await callback.message.answer(
                UNPRICED_ROUTE_MESSAGE,
                reply_markup=build_dropoff_keyboard(dropoffs),
            )
        await callback.answer()
        return

    await state.update_data(dropoff_id=dropoff.id)
    await state.set_state(DeliveryRequestStates.awaiting_confirmation)
    summary = format_message(
        REVIEW_SUMMARY_TEMPLATE,
        review_prompt=REVIEW_PROMPT,
        pickup_name=request.pickup.name,
        dropoff_name=request.dropoff.name,
        currency=request.price.currency,
        amount=request.price.amount,
    )
    if isinstance(callback.message, Message):
        await callback.message.answer(summary, reply_markup=build_review_keyboard())
    await callback.answer()


@router.callback_query(F.data == "delivery:change_pickup")
async def change_pickup_handler(
    callback: CallbackQuery,
    state: FSMContext,
    location_provider: LocationProvider,
) -> None:
    """Return to pickup selection and discard the previous destination."""
    if await state.get_state() != DeliveryRequestStates.awaiting_confirmation.state:
        await callback.answer(STALE_SELECTION_MESSAGE, show_alert=True)
        return

    await state.update_data(pickup_id=None, dropoff_id=None)
    await state.set_state(DeliveryRequestStates.awaiting_pickup)
    if isinstance(callback.message, Message):
        await callback.message.answer(
            PICKUP_PROMPT,
            reply_markup=build_pickup_keyboard(await location_provider.list_locations()),
        )
    await callback.answer()


@router.callback_query(F.data == "delivery:change_dropoff")
async def change_dropoff_handler(
    callback: CallbackQuery,
    state: FSMContext,
    location_provider: LocationProvider,
    delivery_service: DeliveryService,
) -> None:
    """Return to priced destination selection for the current pickup."""
    if await state.get_state() != DeliveryRequestStates.awaiting_confirmation.state:
        await callback.answer(STALE_SELECTION_MESSAGE, show_alert=True)
        return

    data = await state.get_data()
    pickup_id = data.get("pickup_id")
    if not pickup_id:
        await callback.answer(STALE_SELECTION_MESSAGE, show_alert=True)
        return

    try:
        pickup = await resolve_location(location_provider, pickup_id)
    except InvalidLocationError:
        await callback.answer(INVALID_LOCATION_MESSAGE, show_alert=True)
        return

    dropoffs = await get_priced_dropoffs(pickup, location_provider, delivery_service)
    if not dropoffs:
        await state.clear()
        if isinstance(callback.message, Message):
            await callback.message.answer(NO_PRICED_DROPOFFS_MESSAGE)
        await callback.answer()
        return

    await state.update_data(dropoff_id=None)
    await state.set_state(DeliveryRequestStates.awaiting_dropoff)
    if isinstance(callback.message, Message):
        await callback.message.answer(
            (
                f"{DROPOFF_PROMPT}\n\n"
                f"{format_message(SELECTED_PICKUP_LINE_TEMPLATE, pickup_name=pickup.name)}"
            ),
            reply_markup=build_dropoff_keyboard(dropoffs),
        )
    await callback.answer()


@router.callback_query(F.data == "delivery:confirm")
async def confirm_delivery_handler(
    callback: CallbackQuery,
    state: FSMContext,
    location_provider: LocationProvider,
    delivery_service: DeliveryService,
    delivery_request_repository: DeliveryRequestRepository,
) -> None:
    """Revalidate the latest selections and save only after explicit confirmation."""
    if await state.get_state() != DeliveryRequestStates.awaiting_confirmation.state:
        await callback.answer(STALE_SELECTION_MESSAGE, show_alert=True)
        return

    data = await state.get_data()
    pickup_id = data.get("pickup_id")
    dropoff_id = data.get("dropoff_id")
    if not pickup_id or not dropoff_id:
        await callback.answer(STALE_SELECTION_MESSAGE, show_alert=True)
        return
    if pickup_id == dropoff_id:
        await state.clear()
        if isinstance(callback.message, Message):
            await callback.message.answer(SAME_LOCATION_MESSAGE)
        await callback.answer()
        return

    try:
        request = await _resolve_request(state, location_provider, delivery_service)
    except (InvalidLocationError, ManualArrangementRequiredError):
        await state.clear()
        await callback.answer(INVALID_LOCATION_MESSAGE, show_alert=True)
        return

    if request is None:
        await state.clear()
        if isinstance(callback.message, Message):
            await callback.message.answer(UNPRICED_ROUTE_MESSAGE)
        await callback.answer()
        return

    try:
        request_id = await delivery_request_repository.create(request)
    except DeliveryRequestSaveError:
        logger.exception("Failed to save delivery request")
        await state.clear()
        if isinstance(callback.message, Message):
            await callback.message.answer(DELIVERY_REQUEST_SAVE_FAILURE_MESSAGE)
        await callback.answer()
        return

    await state.clear()
    if isinstance(callback.message, Message):
        await callback.message.answer(SAVE_SUCCESS_MESSAGE.format(request_id=request_id))
    await callback.answer()
