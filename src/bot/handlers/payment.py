"""Telegram message and callback handlers for Paystack hosted checkout."""

import logging

from aiogram import F, Router
from aiogram.enums import ParseMode
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.keyboards.delivery import (
    build_payment_email_keyboard,
    build_payment_unavailable_keyboard,
    build_paystack_checkout_keyboard,
    build_retry_payment_keyboard,
)
from bot.messages import (
    INVALID_PAYMENT_EMAIL_MESSAGE,
    PAYMENT_CANCELLATION_FAILED_MESSAGE,
    PAYMENT_CANCELLED_MESSAGE,
    PAYMENT_CHECKOUT_MESSAGE,
    PAYMENT_CONFIRMATION_DELAY_NOTE,
    PAYMENT_EMAIL_PROMPT_MESSAGE,
    PAYMENT_INITIALIZATION_FAILED_MESSAGE,
    PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE,
    PAYMENT_STATUS_CHECK_FAILED_MESSAGE,
    PAYMENT_STATUS_CONFIRMED_MESSAGE,
    PAYMENT_STATUS_PENDING_MESSAGE,
    PAYMENT_UNAVAILABLE_MESSAGE,
)
from bot.states.delivery import DeliveryRequestStates
from models.delivery import CustomerDeliveryRequest, DeliveryRequest, DeliveryRequestStatus
from services.contracts import (
    DeliveryRequestRepository,
    DeliveryRequestRepositoryError,
    DeliveryRequestStatusUpdateError,
)
from services.paystack_service import (
    PaystackInitializationError,
    PaystackNotConfiguredError,
    PaystackPaymentService,
    PaystackVerificationError,
    is_valid_email,
)

router = Router(name="payment")
logger = logging.getLogger(__name__)


def _payment_request_message_values(
    request: DeliveryRequest,
    *,
    payment_status: str | None = None,
) -> dict[str, str]:
    """Format customer-facing details from the persisted delivery request."""
    try:
        delivery_fee = f"{request.price.currency} {request.price.amount:,.2f}"
    except (AttributeError, TypeError, ValueError):
        delivery_fee = "Unavailable"

    if payment_status is None:
        payment_status = (
            "Awaiting payment"
            if request.status is DeliveryRequestStatus.PENDING_PAYMENT
            else request.status.value.replace("_", " ").title()
        )

    return {
        "request_code": request.reference_code or "your delivery request",
        "pickup_name": request.pickup.name,
        "dropoff_name": request.dropoff.name,
        "delivery_fee": delivery_fee,
        "payment_status": payment_status,
    }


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
            PAYMENT_EMAIL_PROMPT_MESSAGE.format(
                **_payment_request_message_values(request)
            ),
            reply_markup=build_payment_email_keyboard(delivery_request_id),
            parse_mode=ParseMode.HTML,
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
        DeliveryRequestStates.awaiting_payment_checkout.state,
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
            PAYMENT_EMAIL_PROMPT_MESSAGE.format(
                **_payment_request_message_values(request)
            ),
            reply_markup=build_payment_email_keyboard(delivery_request_id),
            parse_mode=ParseMode.HTML,
        )
    await callback.answer()


@router.message(DeliveryRequestStates.awaiting_payment_email)
async def collect_payment_email_handler(
    message: Message,
    state: FSMContext,
    payment_service: PaystackPaymentService,
    delivery_request_repository: DeliveryRequestRepository,
    owner_telegram_username: str,
) -> None:
    """Collect the payer email and send a Paystack-hosted checkout link."""
    data = await state.get_data()
    delivery_request_id = data.get("delivery_request_id")
    if (
        not isinstance(delivery_request_id, str)
        or not delivery_request_id
        or message.from_user is None
    ):
        await state.clear()
        await message.answer(PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE)
        return

    try:
        request = await delivery_request_repository.get_pending_for_customer(
            delivery_request_id,
            message.from_user.id,
        )
    except DeliveryRequestRepositoryError:
        logger.exception("Could not reload pending delivery request before checkout")
        await message.answer(
            PAYMENT_INITIALIZATION_FAILED_MESSAGE.format(
                request_code=data.get("request_code", "your delivery request")
            ),
            reply_markup=build_retry_payment_keyboard(delivery_request_id),
        )
        return

    if request is None or not request.reference_code:
        await state.clear()
        await message.answer(PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE)
        return

    request_code = request.reference_code
    retry_keyboard = build_retry_payment_keyboard(delivery_request_id)
    payment_unavailable_keyboard = build_payment_unavailable_keyboard(
        delivery_request_id,
        owner_telegram_username,
        request_code,
    )
    if not payment_service.is_configured:
        await state.clear()
        await message.answer(
            PAYMENT_UNAVAILABLE_MESSAGE.format(request_code=request_code),
            reply_markup=payment_unavailable_keyboard,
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
            reply_markup=payment_unavailable_keyboard,
        )
        return
    except PaystackInitializationError:
        # Cancellation may have won the race after the initial ownership check.
        try:
            still_pending = await delivery_request_repository.get_pending_for_customer(
                delivery_request_id,
                message.from_user.id,
            )
        except DeliveryRequestRepositoryError:
            still_pending = request
        if still_pending is None:
            await state.clear()
            await message.answer(PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE)
            return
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

    # Do not expose a checkout link if the request was cancelled while Paystack
    # initialization was in flight. The repository's conditional cancellation
    # remains the authority for whether the request can proceed.
    try:
        current_request = await delivery_request_repository.get_pending_for_customer(
            delivery_request_id,
            message.from_user.id,
        )
    except DeliveryRequestRepositoryError:
        logger.exception("Could not verify request status after checkout initialization")
        await message.answer(
            PAYMENT_INITIALIZATION_FAILED_MESSAGE.format(request_code=request_code),
            reply_markup=retry_keyboard,
        )
        return

    if current_request is None:
        await state.clear()
        await message.answer(PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE)
        return

    await state.set_state(DeliveryRequestStates.awaiting_payment_checkout)
    await message.answer(
        PAYMENT_CHECKOUT_MESSAGE.format(
            **_payment_request_message_values(
                current_request,
                payment_status=attempt.status.value.replace("_", " ").title(),
            )
        ) + "\n\n" + PAYMENT_CONFIRMATION_DELAY_NOTE,
        reply_markup=build_paystack_checkout_keyboard(
            attempt.checkout_url,
            delivery_request_id,
        ),
    )



@router.callback_query(F.data.startswith("payment:check:"))
async def check_payment_status_handler(
    callback: CallbackQuery,
    delivery_request_repository: DeliveryRequestRepository,
    payment_service: PaystackPaymentService,
) -> None:
    """Check an existing checkout without initializing another payment attempt."""
    delivery_request_id = (callback.data or "").removeprefix("payment:check:")
    try:
        request = await delivery_request_repository.get_for_customer(
            delivery_request_id,
            callback.from_user.id,
        )
        if request is None:
            await callback.answer(PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE, show_alert=True)
            return

        if request.status is not DeliveryRequestStatus.PENDING_PAYMENT:
            if request.payment_status.value == "success":
                if isinstance(callback.message, Message):
                    await callback.message.answer(
                        PAYMENT_STATUS_CONFIRMED_MESSAGE.format(
                            request_code=request.reference_code
                        )
                    )
                await callback.answer()
                return
            await callback.answer(PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE, show_alert=True)
            return

        queued = await payment_service.reconcile_delivery_pending_attempts(
            delivery_request_id
        )
        if queued:
            response = (
                "Paystack reports a successful payment for this request. "
                "We have queued the confirmation for processing. Do not pay again; "
                "we will update you here."
            )
        else:
            response = PAYMENT_STATUS_PENDING_MESSAGE.format(
                request_code=request.reference_code
            )
        if isinstance(callback.message, Message):
            await callback.message.answer(
                response,
                reply_markup=build_retry_payment_keyboard(delivery_request_id),
            )
        await callback.answer()
    except (PaystackVerificationError, PaystackNotConfiguredError):
        logger.exception("Could not verify payment status for request %s", delivery_request_id)
        if isinstance(callback.message, Message):
            await callback.message.answer(PAYMENT_STATUS_CHECK_FAILED_MESSAGE)
        await callback.answer()
    except Exception:
        logger.exception("Payment status check failed for request %s", delivery_request_id)
        if isinstance(callback.message, Message):
            await callback.message.answer(PAYMENT_STATUS_CHECK_FAILED_MESSAGE)
        await callback.answer()
