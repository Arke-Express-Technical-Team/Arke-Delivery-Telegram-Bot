"""Telegram entry point for starting a delivery request."""

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from bot.commands import START_COMMAND
from bot.keyboards.delivery import build_start_keyboard
from bot.messages import WELCOME_MESSAGE
from services.contracts import DeliveryRequestRepository

router = Router(name="start")


@router.message(Command(START_COMMAND))
async def start_handler(
    message: Message,
    delivery_request_repository: DeliveryRequestRepository | None = None,
) -> None:
    """Show the normal entry point and the latest unpaid request when one exists."""
    pending_request_id: str | None = None
    if delivery_request_repository is not None and message.from_user is not None:
        pending = await delivery_request_repository.get_latest_pending_for_customer(
            message.from_user.id
        )
        if pending is not None:
            pending_request_id = pending[0]

    await message.answer(
        WELCOME_MESSAGE,
        reply_markup=build_start_keyboard(pending_request_id),
    )
