"""Telegram entry point for customer and administrator experiences."""

import logging

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from bot.commands import START_COMMAND
from bot.filters.admin import AdminFilter
from bot.filters.courier import CourierFilter
from bot.handlers.admin import build_admin_dashboard
from bot.keyboards.delivery import build_start_keyboard
from bot.keyboards.courier import build_courier_start_keyboard
from bot.messages import ADMIN_DASHBOARD_UNAVAILABLE_MESSAGE, COURIER_WELCOME, WELCOME_MESSAGE
from services.contracts import DeliveryRequestRepository

logger = logging.getLogger(__name__)
router = Router(name="start")


@router.message(Command(START_COMMAND), AdminFilter())
async def admin_start_handler(
    message: Message,
    delivery_request_repository: DeliveryRequestRepository,
) -> None:
    """Open the paid-request operations dashboard for an authorized admin."""
    try:
        page = await delivery_request_repository.list_paid_for_review(limit=5, offset=0)
        dashboard_text, keyboard = build_admin_dashboard(page, offset=0)
    except Exception:
        logger.exception("Could not load the administrator dashboard")
        await message.answer(ADMIN_DASHBOARD_UNAVAILABLE_MESSAGE)
        return
    await message.answer(dashboard_text, reply_markup=keyboard, parse_mode="HTML")


@router.message(Command(START_COMMAND), CourierFilter())
async def courier_start_handler(message: Message) -> None:
    """Open the courier work queue for an allowlisted courier."""
    await message.answer(
        COURIER_WELCOME,
        reply_markup=build_courier_start_keyboard(),
        parse_mode="HTML",
    )


@router.message(Command(START_COMMAND))
async def start_handler(
    message: Message,
    delivery_request_repository: DeliveryRequestRepository | None = None,
) -> None:
    """Show the normal entry point and latest unpaid request when one exists."""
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
