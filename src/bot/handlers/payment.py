"""Telegram message handlers for Paystack hosted checkout."""

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot.keyboards.delivery import build_paystack_checkout_keyboard
from bot.messages import (
    INVALID_PAYMENT_EMAIL_MESSAGE,
    PAYMENT_CHECKOUT_MESSAGE,
    PAYMENT_INITIALIZATION_FAILED_MESSAGE,
    PAYMENT_UNAVAILABLE_MESSAGE,
)
from bot.states.delivery import DeliveryRequestStates
from services.paystack_service import (
    PaystackInitializationError,
    PaystackNotConfiguredError,
    PaystackPaymentService,
    is_valid_email,
)

router = Router(name="payment")


@router.message(DeliveryRequestStates.awaiting_payment_email, F.text)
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

    if not payment_service.is_configured:
        await state.clear()
        await message.answer(PAYMENT_UNAVAILABLE_MESSAGE)
        return

    email = (message.text or "").strip()
    if not is_valid_email(email):
        await message.answer(INVALID_PAYMENT_EMAIL_MESSAGE)
        return

    try:
        attempt = await payment_service.start_checkout(delivery_request_id, email)
    except PaystackNotConfiguredError:
        await state.clear()
        await message.answer(PAYMENT_UNAVAILABLE_MESSAGE)
        return
    except PaystackInitializationError:
        await message.answer(PAYMENT_INITIALIZATION_FAILED_MESSAGE)
        return

    if not attempt.checkout_url:
        await message.answer(PAYMENT_INITIALIZATION_FAILED_MESSAGE)
        return

    await state.clear()
    await message.answer(
        PAYMENT_CHECKOUT_MESSAGE.format(amount=attempt.amount),
        reply_markup=build_paystack_checkout_keyboard(attempt.checkout_url),
    )
