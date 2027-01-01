"""Telegram handlers for the complete delivery-request conversation."""

import logging
from dataclasses import replace

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.keyboards.delivery import (
    build_dropoff_keyboard,
    build_other_pickup_keyboard,
    build_payment_choice_keyboard,
    build_pickup_keyboard,
    build_review_keyboard,
    build_start_keyboard,
)
from bot.messages import (
    DELIVERY_FLOW_CANCELLED_MESSAGE,
    DELIVERY_REQUEST_SAVE_FAILURE_MESSAGE,
    INVALID_LOCATION_MESSAGE,
    NO_PRICED_DROPOFFS_MESSAGE,
    OTHER_PICKUP_MESSAGE_TEMPLATE,
    PICKUP_LOCATIONS_UNAVAILABLE_MESSAGE,
    PICKUP_PROMPT,
    REVIEW_PROMPT,
    REVIEW_SUMMARY_TEMPLATE,
    SAME_LOCATION_MESSAGE,
    SAVE_SUCCESS_MESSAGE,
    STALE_SELECTION_MESSAGE,
    UNPRICED_ROUTE_MESSAGE,
    format_dropoff_prompt,
    format_message,
)
from bot.states.delivery import DeliveryRequestStates
from models.delivery import DeliveryRequest, ManualArrangementRequiredError
from services.contracts import (
    DeliveryRequestRepository,
    DeliveryRequestSaveError,
    LocationProvider,
)
from services.delivery_service import DeliveryService
from services.validation import InvalidLocationError, resolve_location

logger = logging.getLogger(__name__)
router = Router(name="delivery")


async def _respond_to_stale_selection(callback: CallbackQuery) -> None:
    """Explain an expired selection and provide a path back to Home."""
    await callback.answer(STALE_SELECTION_MESSAGE, show_alert=True)
    if isinstance(callback.message, Message):
        await callback.message.answer(
            STALE_SELECTION_MESSAGE,
            reply_markup=build_start_keyboard(),
        )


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


@router.callback_query(F.data == "delivery:cancel")
async def cancel_delivery_flow_handler(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    """Discard only the unsaved delivery draft and return to the customer menu."""
    await state.clear()
    if isinstance(callback.message, Message):
        await callback.message.answer(
            DELIVERY_FLOW_CANCELLED_MESSAGE,
            reply_markup=build_start_keyboard(),
        )
    await callback.answer()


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
    owner_telegram_username: str,
) -> None:
    """Validate the pickup, then show only drop-off locations with configured prices."""
    if await state.get_state() != DeliveryRequestStates.awaiting_pickup.state:
        await _respond_to_stale_selection(callback)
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
            await callback.message.answer(
                OTHER_PICKUP_MESSAGE_TEMPLATE.format(
                    owner_telegram_username=owner_telegram_username,
                ),
                reply_markup=build_other_pickup_keyboard(owner_telegram_username),
            )
        await callback.answer()
        return

    dropoffs = await delivery_service.get_priced_dropoffs(
        pickup,
        await location_provider.list_locations(),
    )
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
            format_dropoff_prompt(pickup.name),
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
        await _respond_to_stale_selection(callback)
        return

    data = await state.get_data()
    pickup_id = data.get("pickup_id")
    if not pickup_id:
        await _respond_to_stale_selection(callback)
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
        dropoffs = await delivery_service.get_priced_dropoffs(
            pickup,
            await location_provider.list_locations(),
        )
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
    if await state.get_state() not in {
        DeliveryRequestStates.awaiting_dropoff.state,
        DeliveryRequestStates.awaiting_confirmation.state,
    }:
        await _respond_to_stale_selection(callback)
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
        await _respond_to_stale_selection(callback)
        return

    data = await state.get_data()
    pickup_id = data.get("pickup_id")
    if not pickup_id:
        await _respond_to_stale_selection(callback)
        return

    try:
        pickup = await resolve_location(location_provider, pickup_id)
    except InvalidLocationError:
        await callback.answer(INVALID_LOCATION_MESSAGE, show_alert=True)
        return

    dropoffs = await delivery_service.get_priced_dropoffs(
        pickup,
        await location_provider.list_locations(),
    )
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
            format_dropoff_prompt(pickup.name),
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
    """Revalidate and save once per Telegram review message before requesting payment."""
    if await state.get_state() != DeliveryRequestStates.awaiting_confirmation.state:
        await callback.answer(STALE_SELECTION_MESSAGE, show_alert=True)
        return

    data = await state.get_data()
    pickup_id = data.get("pickup_id")
    dropoff_id = data.get("dropoff_id")
    if not pickup_id or not dropoff_id:
        await _respond_to_stale_selection(callback)
        return
    if pickup_id == dropoff_id:
        await state.clear()
        if isinstance(callback.message, Message):
            await callback.message.answer(SAME_LOCATION_MESSAGE)
        await callback.answer()
        return

    if not isinstance(callback.message, Message):
        await callback.answer(STALE_SELECTION_MESSAGE, show_alert=True)
        return

    try:
        request = await _resolve_request(state, location_provider, delivery_service)
    except (InvalidLocationError, ManualArrangementRequiredError):
        await state.clear()
        await callback.answer(INVALID_LOCATION_MESSAGE, show_alert=True)
        return

    if request is None:
        await state.clear()
        await callback.message.answer(UNPRICED_ROUTE_MESSAGE)
        await callback.answer()
        return

    # The review message ID remains stable across repeated Telegram callback updates
    # and application restarts. The database unique index is the cross-worker guard.
    idempotency_key = (
        f"telegram:{callback.message.chat.id}:"
        f"{callback.from_user.id}:{callback.message.message_id}"
    )
    try:
        request_with_customer = replace(
            request,
            customer_telegram_id=callback.from_user.id,
            customer_telegram_username=callback.from_user.username,
        )
        saved_request = await delivery_request_repository.create(
            request_with_customer,
            idempotency_key=idempotency_key,
        )
    except DeliveryRequestSaveError:
        logger.exception("Failed to save delivery request")
        # Keep the confirmation state so this same review message can be retried.
        await callback.message.answer(DELIVERY_REQUEST_SAVE_FAILURE_MESSAGE)
        await callback.answer()
        return

    request_id = saved_request.id
    request_code = saved_request.reference_code
    await state.clear()
    await state.update_data(
        delivery_request_id=request_id,
        request_code=request_code,
    )
    await state.set_state(DeliveryRequestStates.awaiting_payment_choice)
    logger.info(
        "Saved delivery request %s (internal UUID %s)",
        request_code,
        request_id,
    )
    await callback.message.answer(
        SAVE_SUCCESS_MESSAGE.format(request_code=request_code),
        reply_markup=build_payment_choice_keyboard(request_id),
    )
    await callback.answer()
