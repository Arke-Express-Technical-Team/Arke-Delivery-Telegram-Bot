"""Role-aware Telegram entry point and Home navigation."""

import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.filters.admin import AdminFilter
from bot.filters.courier import CourierFilter
from bot.handlers.admin import build_admin_dashboard
from bot.keyboards.courier import build_courier_start_keyboard
from bot.keyboards.delivery import build_start_keyboard
from bot.messages import (
    ADMIN_DASHBOARD_UNAVAILABLE_MESSAGE,
    COURIER_WELCOME,
    START_REQUEST_LOOKUP_FAILED_MESSAGE,
    WELCOME_MESSAGE,
)
from services.contracts import DeliveryRequestRepository

logger = logging.getLogger(__name__)
router = Router(name="start")
START_PAGE_SIZE = 5


async def _render_home(callback: CallbackQuery, text: str, keyboard: object) -> None:
    """Edit the current screen, falling back to a new message if it is no longer editable."""
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(
                text,
                reply_markup=keyboard,
                parse_mode="HTML",
            )
        except TelegramBadRequest as exc:
            if "message is not modified" not in exc.message.lower():
                await callback.message.answer(
                    text,
                    reply_markup=keyboard,
                    parse_mode="HTML",
                )
    await callback.answer()


async def _customer_home_content(
    repository: DeliveryRequestRepository,
    customer_telegram_id: int,
) -> tuple[str, object]:
    """Return the customer menu and any saved pending request recovery action."""
    pending_request_id: str | None = None
    lookup_failed = False
    try:
        pending = await repository.get_latest_pending_for_customer(customer_telegram_id)
        if pending is not None:
            pending_request_id = pending[0]
    except Exception:
        lookup_failed = True
        logger.exception("Could not reload customer's latest pending request")
    welcome = WELCOME_MESSAGE
    if lookup_failed:
        welcome = f"{welcome}\n\n{START_REQUEST_LOOKUP_FAILED_MESSAGE}"
    return welcome, build_start_keyboard(pending_request_id)


@router.message(Command("start"), AdminFilter())
async def admin_start_handler(
    message: Message,
    delivery_request_repository: DeliveryRequestRepository,
    state: FSMContext | None = None,
) -> None:
    """Open the paid-request dashboard for an authorized administrator."""
    if state is not None:
        await state.clear()
    try:
        page = await delivery_request_repository.list_paid_for_review(
            limit=START_PAGE_SIZE,
            offset=0,
        )
        dashboard_text, keyboard = build_admin_dashboard(page, offset=0)
    except Exception:
        logger.exception("Could not load the administrator dashboard")
        await message.answer(ADMIN_DASHBOARD_UNAVAILABLE_MESSAGE)
        return
    await message.answer(dashboard_text, reply_markup=keyboard, parse_mode="HTML")


@router.message(Command("start"), CourierFilter())
async def courier_start_handler(
    message: Message,
    state: FSMContext | None = None,
) -> None:
    """Open the courier work queue for an allowlisted courier."""
    if state is not None:
        await state.clear()
    await message.answer(
        COURIER_WELCOME,
        reply_markup=build_courier_start_keyboard(),
        parse_mode="HTML",
    )


@router.message(Command("start"))
async def start_handler(
    message: Message,
    delivery_request_repository: DeliveryRequestRepository | None = None,
    state: FSMContext | None = None,
) -> None:
    """Open customer Home and restore pending-request access after a restart."""
    if state is not None:
        await state.clear()
    if message.from_user is not None and delivery_request_repository is not None:
        welcome, keyboard = await _customer_home_content(
            delivery_request_repository,
            message.from_user.id,
        )
    else:
        welcome, keyboard = WELCOME_MESSAGE, build_start_keyboard()
    await message.answer(welcome, reply_markup=keyboard)


@router.callback_query(F.data == "navigation:home", AdminFilter())
async def admin_home_callback(
    callback: CallbackQuery,
    state: FSMContext,
    delivery_request_repository: DeliveryRequestRepository,
) -> None:
    """Return administrators to the paid-request dashboard."""
    await state.clear()
    try:
        page = await delivery_request_repository.list_paid_for_review(
            limit=START_PAGE_SIZE,
            offset=0,
        )
        dashboard_text, keyboard = build_admin_dashboard(page, offset=0)
    except Exception:
        logger.exception("Could not reload administrator Home")
        await callback.answer(ADMIN_DASHBOARD_UNAVAILABLE_MESSAGE, show_alert=True)
        return
    await _render_home(callback, dashboard_text, keyboard)


@router.callback_query(F.data == "navigation:home", CourierFilter())
async def courier_home_callback(
    callback: CallbackQuery,
    state: FSMContext,
) -> None:
    """Return couriers to their assigned-work entry point."""
    await state.clear()
    await _render_home(callback, COURIER_WELCOME, build_courier_start_keyboard())


@router.callback_query(F.data == "navigation:home")
async def customer_home_callback(
    callback: CallbackQuery,
    state: FSMContext,
    delivery_request_repository: DeliveryRequestRepository,
) -> None:
    """Return customers to Home and restore any saved pending payment."""
    await state.clear()
    welcome, keyboard = await _customer_home_content(
        delivery_request_repository,
        callback.from_user.id,
    )
    await _render_home(callback, welcome, keyboard)
