"""Telegram message and callback handlers for Paystack hosted checkout."""

import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.keyboards.delivery import (
    build_payment_email_keyboard,
    build_paystack_checkout_keyboard,
    build_retry_payment_keyboard,
)
from bot.messages import (
    INVALID_PAYMENT_EMAIL_MESSAGE,
    PAYMENT_CANCELLATION_FAILED_MESSAGE,
    PAYMENT_CANCELLED_MESSAGE,
    PAYMENT_CHECKOUT_MESSAGE,
    PAYMENT_EMAIL_PROMPT_MESSAGE,
    PAYMENT_INITIALIZATION_FAILED_MESSAGE,
    PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE,
    PAYMENT_UNAVAILABLE_MESSAGE,
)
from bot.states.delivery import DeliveryRequestStates
from services.contracts import (
    DeliveryRequestRepository,
    DeliveryRequestStatusUpdateError,
)
from services.paystack_service import (
    PaystackInitializationError,
    PaystackNotConfiguredError,
    PaystackPaymentService,
    is_valid_email,
)

router = Router(name="payment")
logger = logging.getLogger(__name__)


@router.callback_query(F.data.startswith("payment:pay:"))
async def start_payment_email_handler(
    callback: CallbackQuery,
    state: FSMContext,
    delivery_request_repository: DeliveryRequestRepository,
) -> None:
    """Move an explicitly selected pending request into email collection."""
    delivery_request_id = (callback.data or "").removeprefix("payment:pay:")
    state_data = await state.get_data()
    if (
        await state.get_state() != DeliveryRequestStates.awaiting_payment_choice.state
        or state_data.get("delivery_request_id") != delivery_request_id
    ):
        await callback.answer(PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE, show_alert=True)
        return

    request = await delivery_request_repository.get_pending_for_customer(
        delivery_request_id,
        callback.from_user.id,
    )
    if request is None:
        await state.clear()
        await callback.answer(PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE, show_alert=True)
        return

    request_code = request.reference_code
    if not request_code:
        logger.error(
            "Pending delivery request %s has no human-readable reference",
            delivery_request_id,
        )
        await callback.answer(PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE, show_alert=True)
        return

    await state.update_data(request_code=request_code)
    await state.set_state(DeliveryRequestStates.awaiting_payment_email)
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(
            PAYMENT_EMAIL_PROMPT_MESSAGE.format(request_code=request_code),
            reply_markup=build_payment_email_keyboard(delivery_request_id),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("payment:cancel:"))
async def cancel_pending_delivery_request_handler(
    callback: CallbackQuery,
    state: FSMContext,
    delivery_request_repository: DeliveryRequestRepository,
) -> None:
    """Cancel only the caller's request while its persisted status is pending_payment."""
    delivery_request_id = (callback.data or "").removeprefix("payment:cancel:")
    state_data = await state.get_data()
    active_states = {
        DeliveryRequestStates.awaiting_payment_choice.state,
        DeliveryRequestStates.awaiting_payment_email.state,
    }
    if (
        await state.get_state() not in active_states
        or state_data.get("delivery_request_id") != delivery_request_id
    ):
        await callback.answer(PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE, show_alert=True)
        return

    try:
        cancelled_request = await delivery_request_repository.cancel_pending_for_customer(
            delivery_request_id,
            callback.from_user.id,
        )
    except DeliveryRequestStatusUpdateError:
        logger.exception("Failed to cancel pending delivery request")
        await callback.answer(
            PAYMENT_CANCELLATION_FAILED_MESSAGE,
            show_alert=True,
        )
        return

    if cancelled_request is None:
        await callback.answer(PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE, show_alert=True)
        return

    await state.clear()
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(
            PAYMENT_CANCELLED_MESSAGE.format(
                request_code=cancelled_request.reference_code or "your request"
            )
        )
    await callback.answer()


@router.callback_query(
    F.data.startswith("payment:retry:") | F.data.startswith("payment:resume:")
)
async def retry_or_resume_payment_handler(
    callback: CallbackQuery,
    state: FSMContext,
    delivery_request_repository: DeliveryRequestRepository,
) -> None:
    """Reload a customer's saved pending request and return to email collection."""
    callback_data = callback.data or ""
    delivery_request_id = callback_data.rsplit(":", maxsplit=1)[-1]
    request = await delivery_request_repository.get_pending_for_customer(
        delivery_request_id,
        callback.from_user.id,
    )
    if request is None:
        await callback.answer(PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE, show_alert=True)
        return

    request_code = request.reference_code
    if not request_code:
        await callback.answer(PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE, show_alert=True)
        return

    await state.clear()
    await state.update_data(
        delivery_request_id=delivery_request_id,
        request_code=request_code,
    )
    await state.set_state(DeliveryRequestStates.awaiting_payment_email)
    if isinstance(callback.message, Message):
        await callback.message.answer(
            PAYMENT_EMAIL_PROMPT_MESSAGE.format(request_code=request_code),
            reply_markup=build_payment_email_keyboard(delivery_request_id),
        )
    await callback.answer()


@router.message(DeliveryRequestStates.awaiting_payment_email)
async def collect_payment_email_handler(
    message: Message,
    state: FSMContext,
    payment_service: PaystackPaymentService,
) -> None:
    """Collect the payer email and send a Paystack-hosted checkout link."""
    data = await state.get_data()
    delivery_request_id = data.get("delivery_request_id")
    if not isinstance(delivery_request_id, str) or not delivery_request_id:
        await state.clear()
        await message.answer(
            PAYMENT_INITIALIZATION_FAILED_MESSAGE.format(
                request_code="your delivery request"
            )
        )
        return

    request_code = data.get("request_code")
    if not isinstance(request_code, str) or not request_code:
        request_code = "your delivery request"

    retry_keyboard = build_retry_payment_keyboard(delivery_request_id)
    if not payment_service.is_configured:
        await state.clear()
        await message.answer(
            PAYMENT_UNAVAILABLE_MESSAGE.format(request_code=request_code),
            reply_markup=retry_keyboard,
        )
        return

    email = (message.text or "").strip()
    if not is_valid_email(email):
        await message.answer(INVALID_PAYMENT_EMAIL_MESSAGE)
        return

    try:
        attempt = await payment_service.start_checkout(delivery_request_id, email)
    except PaystackNotConfiguredError:
        await state.clear()
        await message.answer(
            PAYMENT_UNAVAILABLE_MESSAGE.format(request_code=request_code),
            reply_markup=retry_keyboard,
        )
        return
    except PaystackInitializationError:
        await message.answer(
            PAYMENT_INITIALIZATION_FAILED_MESSAGE.format(request_code=request_code),
            reply_markup=retry_keyboard,
        )
        return

    if not attempt.checkout_url:
        await message.answer(
            PAYMENT_INITIALIZATION_FAILED_MESSAGE.format(request_code=request_code),
            reply_markup=retry_keyboard,
        )
        return

    await state.clear()
    await message.answer(
        PAYMENT_CHECKOUT_MESSAGE.format(
            amount=attempt.amount,
            request_code=request_code,
        ),
        reply_markup=build_paystack_checkout_keyboard(attempt.checkout_url),
    )
