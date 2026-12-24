"""Telegram message and callback handlers for Paystack hosted checkout."""

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.keyboards.delivery import (
    build_paystack_checkout_keyboard,
    build_retry_payment_keyboard,
)
from bot.messages import (
    INVALID_PAYMENT_EMAIL_MESSAGE,
    PAYMENT_CHECKOUT_MESSAGE,
    PAYMENT_INITIALIZATION_FAILED_MESSAGE,
    PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE,
    PAYMENT_RETRY_PROMPT_MESSAGE,
    PAYMENT_UNAVAILABLE_MESSAGE,
)
from bot.states.delivery import DeliveryRequestStates
from services.contracts import DeliveryRequestRepository
from services.paystack_service import (
    PaystackInitializationError,
    PaystackNotConfiguredError,
    PaystackPaymentService,
    is_valid_email,
)

router = Router(name="payment")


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

    await state.clear()
    await state.update_data(delivery_request_id=delivery_request_id)
    await state.set_state(DeliveryRequestStates.awaiting_payment_email)
    if isinstance(callback.message, Message):
        await callback.message.answer(PAYMENT_RETRY_PROMPT_MESSAGE)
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
        await message.answer(PAYMENT_INITIALIZATION_FAILED_MESSAGE)
        return

    retry_keyboard = build_retry_payment_keyboard(delivery_request_id)
    if not payment_service.is_configured:
        await state.clear()
        await message.answer(
            PAYMENT_UNAVAILABLE_MESSAGE,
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
            PAYMENT_UNAVAILABLE_MESSAGE,
            reply_markup=retry_keyboard,
        )
        return
    except PaystackInitializationError:
        await message.answer(
            PAYMENT_INITIALIZATION_FAILED_MESSAGE,
            reply_markup=retry_keyboard,
        )
        return

    if not attempt.checkout_url:
        await message.answer(
            PAYMENT_INITIALIZATION_FAILED_MESSAGE,
            reply_markup=retry_keyboard,
        )
        return

    await state.clear()
    await message.answer(
        PAYMENT_CHECKOUT_MESSAGE.format(amount=attempt.amount),
        reply_markup=build_paystack_checkout_keyboard(attempt.checkout_url),
    )
