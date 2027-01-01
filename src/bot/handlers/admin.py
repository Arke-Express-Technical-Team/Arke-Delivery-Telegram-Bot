"""Authorized Telegram handlers for paid-request administration."""

import logging
from datetime import UTC, datetime
from html import escape
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from bot.filters.admin import AdminFilter
from bot.keyboards.admin import (
    build_admin_back_to_dashboard_keyboard,
    build_admin_dashboard_keyboard,
    build_admin_request_keyboard,
)
from bot.messages import (
    ADMIN_ACCEPTED_MESSAGE_TEMPLATE,
    ADMIN_ACCESS_DENIED_MESSAGE,
    ADMIN_DASHBOARD_MESSAGE_TEMPLATE,
    ADMIN_DASHBOARD_UNAVAILABLE_MESSAGE,
    ADMIN_EMPTY_DASHBOARD_MESSAGE,
    ADMIN_PAYMENT_SUCCESS_LABEL,
    ADMIN_REQUEST_ALREADY_HANDLED_ALERT,
    ADMIN_REQUEST_ALREADY_HANDLED_MESSAGE,
    ADMIN_REQUEST_CARD_TEMPLATE,
    ADMIN_REQUEST_DETAILS_TEMPLATE,
    ADMIN_REQUEST_NOT_REVIEWABLE_MESSAGE,
    ADMIN_UNKNOWN_ACTION_MESSAGE,
    format_message,
)
from models.delivery import AdminDeliveryRequest, PaidDeliveryRequestPage
from services.contracts import DeliveryRequestRepository
from services.telegram_username_service import TelegramUsernameResolver

logger = logging.getLogger(__name__)
router = Router(name="admin")
ADMIN_DASHBOARD_PAGE_SIZE = 5
LAGOS_TIMEZONE = ZoneInfo("Africa/Lagos")


def _format_request_card(request: AdminDeliveryRequest) -> str:
    return format_message(
        ADMIN_REQUEST_CARD_TEMPLATE,
        request_code=escape(request.reference_code),
        pickup_name=escape(request.pickup.name),
        dropoff_name=escape(request.dropoff.name),
        currency=escape(request.price.currency),
        amount=request.price.amount,
    )


def build_admin_dashboard(
    page: PaidDeliveryRequestPage,
    *,
    offset: int,
) -> tuple[str, InlineKeyboardMarkup]:
    """Render a paginated paid-request dashboard and its navigation keyboard."""
    if page.requests:
        request_cards = "\n\n".join(
            _format_request_card(request) for request in page.requests
        )
        message = format_message(
            ADMIN_DASHBOARD_MESSAGE_TEMPLATE,
            pending_count=page.total,
            request_cards=request_cards,
        )
    else:
        message = format_message(
            ADMIN_EMPTY_DASHBOARD_MESSAGE,
            pending_count=page.total,
        )

    keyboard = build_admin_dashboard_keyboard(
        page.requests,
        offset=offset,
        total=page.total,
        page_size=ADMIN_DASHBOARD_PAGE_SIZE,
    )
    return message, keyboard


def _format_created_at(value: datetime) -> str:
    timestamp = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    local_timestamp = timestamp.astimezone(LAGOS_TIMEZONE)
    return local_timestamp.strftime("%d %b %Y, %I:%M %p WAT")


def format_admin_request_details(
    request: AdminDeliveryRequest,
    *,
    customer_username: str,
) -> str:
    """Render paid-request details using a display username, never a Telegram ID."""
    return format_message(
        ADMIN_REQUEST_DETAILS_TEMPLATE,
        request_code=escape(request.reference_code),
        status=escape(request.status.value.replace("_", " ").title()),
        customer_username=escape(customer_username),
        pickup_name=escape(request.pickup.name),
        dropoff_name=escape(request.dropoff.name),
        currency=escape(request.price.currency),
        amount=request.price.amount,
        payment_status=ADMIN_PAYMENT_SUCCESS_LABEL,
        created_at=escape(_format_created_at(request.created_at)),
    )


async def _show_dashboard(
    callback: CallbackQuery,
    repository: DeliveryRequestRepository,
    *,
    offset: int,
) -> None:
    """Fetch and render a valid page using current persisted state."""
    safe_offset = max(0, offset)
    page = await repository.list_paid_for_review(
        limit=ADMIN_DASHBOARD_PAGE_SIZE,
        offset=safe_offset,
    )
    if not page.total:
        safe_offset = 0
    elif safe_offset >= page.total:
        safe_offset = ((page.total - 1) // ADMIN_DASHBOARD_PAGE_SIZE) * ADMIN_DASHBOARD_PAGE_SIZE
        page = await repository.list_paid_for_review(
            limit=ADMIN_DASHBOARD_PAGE_SIZE,
            offset=safe_offset,
        )
    text, keyboard = build_admin_dashboard(page, offset=safe_offset)
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(
                text,
                reply_markup=keyboard,
                parse_mode="HTML",
            )
        except TelegramBadRequest as exc:
            # Telegram reports an unchanged message as a bad request.
            if "message is not modified" not in exc.message.lower():
                raise
    await callback.answer()


@router.callback_query(F.data.startswith("admin:"), AdminFilter())
async def admin_action_handler(
    callback: CallbackQuery,
    delivery_request_repository: DeliveryRequestRepository,
    telegram_username_resolver: TelegramUsernameResolver,
) -> None:
    """Dispatch an admin callback after rechecking its numeric Telegram identity."""
    callback_data = callback.data or ""
    try:
        action, _, value = callback_data.partition(":")
        operation, _, argument = value.partition(":")
        if action != "admin":
            await callback.answer(ADMIN_UNKNOWN_ACTION_MESSAGE, show_alert=True)
            return

        if operation == "page":
            try:
                offset = int(argument)
            except ValueError:
                await callback.answer(ADMIN_UNKNOWN_ACTION_MESSAGE, show_alert=True)
                return
            await _show_dashboard(callback, delivery_request_repository, offset=offset)
            return

        if operation == "view":
            request_id, separator, offset_value = argument.partition(":")
            try:
                dashboard_offset = int(offset_value) if separator else 0
            except ValueError:
                await callback.answer(ADMIN_UNKNOWN_ACTION_MESSAGE, show_alert=True)
                return
            request = await delivery_request_repository.get_paid_for_review(request_id)
            if request is None:
                await callback.answer(
                    ADMIN_REQUEST_NOT_REVIEWABLE_MESSAGE,
                    show_alert=True,
                )
                return
            customer_username = await telegram_username_resolver.resolve_display_username(
                request.customer_telegram_id,
                fallback_username=request.customer_telegram_username,
            )
            if isinstance(callback.message, Message):
                await callback.message.edit_text(
                    format_admin_request_details(
                        request,
                        customer_username=customer_username,
                    ),
                    reply_markup=build_admin_request_keyboard(
                        request_id,
                        dashboard_offset=dashboard_offset,
                    ),
                    parse_mode="HTML",
                )
            await callback.answer()
            return

        if operation == "accept":
            accepted = await delivery_request_repository.accept_paid_request(
                argument,
                callback.from_user.id,
            )
            if accepted is None:
                if isinstance(callback.message, Message):
                    await callback.message.edit_text(
                        ADMIN_REQUEST_ALREADY_HANDLED_MESSAGE,
                        reply_markup=build_admin_back_to_dashboard_keyboard(),
                    )
                await callback.answer(
                    ADMIN_REQUEST_ALREADY_HANDLED_ALERT,
                    show_alert=True,
                )
                return
            if isinstance(callback.message, Message):
                await callback.message.edit_text(
                    format_message(
                        ADMIN_ACCEPTED_MESSAGE_TEMPLATE,
                        request_code=escape(accepted.reference_code),
                    ),
                    reply_markup=build_admin_back_to_dashboard_keyboard(),
                )
            await callback.answer()
            return

        await callback.answer(ADMIN_UNKNOWN_ACTION_MESSAGE, show_alert=True)
    except Exception:
        logger.exception("Administrator action failed")
        await callback.answer(ADMIN_DASHBOARD_UNAVAILABLE_MESSAGE, show_alert=True)


@router.callback_query(F.data.startswith("admin:"))
async def reject_unauthorized_admin_callback(callback: CallbackQuery) -> None:
    """Answer forged or stale admin callbacks from non-allowlisted Telegram users."""
    await callback.answer(ADMIN_ACCESS_DENIED_MESSAGE, show_alert=True)
