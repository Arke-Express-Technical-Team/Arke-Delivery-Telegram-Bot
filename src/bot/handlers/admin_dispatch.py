"""Administrator dispatch queue, courier assignment, and reassignment handlers."""

import logging
from datetime import UTC, datetime
from html import escape
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.filters.admin import AdminFilter
from bot.keyboards.admin_dispatch import (
    build_admin_dispatch_queue_keyboard,
    build_admin_dispatch_reassignment_keyboard,
    build_admin_dispatch_request_keyboard,
)
from bot.messages import (
    ADMIN_DISPATCH_ACTIVE_EMPTY,
    ADMIN_DISPATCH_ACTIVE_TITLE,
    ADMIN_DISPATCH_ASSIGNED,
    ADMIN_DISPATCH_NO_COURIERS,
    ADMIN_DISPATCH_NO_REPLACEMENT,
    ADMIN_DISPATCH_QUEUE_EMPTY,
    ADMIN_DISPATCH_QUEUE_TITLE,
    ADMIN_DISPATCH_REASSIGN_CHOOSE,
    ADMIN_DISPATCH_REASSIGN_PROMPT,
    ADMIN_DISPATCH_REASSIGNED,
    ADMIN_DISPATCH_REQUEST_CARD,
    ADMIN_DISPATCH_REQUEST_DETAILS,
    ADMIN_DISPATCH_SAME_COURIER,
    ADMIN_DISPATCH_STALE,
    ADMIN_DISPATCH_UNAVAILABLE,
    OPERATION_REASON_INVALID,
    format_message,
)
from bot.states.delivery import AdminStates
from models.delivery import AdminDeliveryRequest, AdminDeliveryRequestPage
from services.contracts import DeliveryRequestRepository
from services.telegram_username_service import TelegramUsernameResolver

logger = logging.getLogger(__name__)
router = Router(name="admin_dispatch")
PAGE_SIZE = 5
LAGOS_TIMEZONE = ZoneInfo("Africa/Lagos")


def _timestamp(value: datetime | None) -> str:
    if value is None:
        return "Not recorded"
    timestamp = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return timestamp.astimezone(LAGOS_TIMEZONE).strftime("%d %b %Y, %I:%M %p WAT")


def _format_dispatch_details(
    request: AdminDeliveryRequest,
    *,
    customer_username: str,
    courier_username: str,
) -> str:
    return format_message(
        ADMIN_DISPATCH_REQUEST_DETAILS,
        request_code=escape(request.reference_code),
        status=escape(request.status.value.replace("_", " ").title()),
        customer_username=escape(customer_username),
        pickup_name=escape(request.pickup.name),
        dropoff_name=escape(request.dropoff.name),
        currency=escape(request.price.currency),
        amount=request.price.amount,
        courier_username=escape(courier_username),
        assigned_at=escape(_timestamp(request.assigned_at)),
    )


def _format_dispatch_queue(
    page: AdminDeliveryRequestPage, request_group: str
) -> str:
    if request_group == "accepted":
        title = format_message(ADMIN_DISPATCH_QUEUE_TITLE, total=page.total)
        empty = ADMIN_DISPATCH_QUEUE_EMPTY
    else:
        title = format_message(ADMIN_DISPATCH_ACTIVE_TITLE, total=page.total)
        empty = ADMIN_DISPATCH_ACTIVE_EMPTY
    if not page.requests:
        return f"{title}\n\n{empty}"
    cards = "\n\n".join(
        format_message(
            ADMIN_DISPATCH_REQUEST_CARD,
            request_code=escape(request.reference_code),
            pickup_name=escape(request.pickup.name),
            dropoff_name=escape(request.dropoff.name),
            status=escape(request.status.value.replace("_", " ").title()),
        )
        for request in page.requests
    )
    return f"{title}\n\n{cards}"


async def _show_queue(
    callback: CallbackQuery,
    repository: DeliveryRequestRepository,
    request_group: str,
    offset: int,
) -> None:
    page = await repository.list_admin_dispatch_requests(
        request_group, limit=PAGE_SIZE, offset=max(0, offset)
    )
    safe_offset = max(0, offset)
    if safe_offset >= page.total and page.total:
        safe_offset = ((page.total - 1) // PAGE_SIZE) * PAGE_SIZE
        page = await repository.list_admin_dispatch_requests(
            request_group, limit=PAGE_SIZE, offset=safe_offset
        )
    text = _format_dispatch_queue(page, request_group)
    keyboard = build_admin_dispatch_queue_keyboard(
        page, request_group=request_group, offset=safe_offset, page_size=PAGE_SIZE
    )
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(
                text,
                reply_markup=keyboard,
                parse_mode="HTML",
            )
        except TelegramBadRequest as error:
            # Telegram rejects an edit when the freshly fetched view is unchanged.
            # That is a successful no-op refresh, not a dispatch failure.
            if "message is not modified" not in str(error).lower():
                raise
    await callback.answer()


@router.callback_query(F.data.startswith("admin:d:"), AdminFilter())
async def admin_dispatch_action_handler(
    callback: CallbackQuery,
    state: FSMContext,
    delivery_request_repository: DeliveryRequestRepository,
    courier_telegram_user_ids: frozenset[int],
    telegram_username_resolver: TelegramUsernameResolver,
) -> None:
    parts = (callback.data or "").split(":")
    try:
        if len(parts) < 4 or parts[:2] != ["admin", "d"]:
            await callback.answer(ADMIN_DISPATCH_STALE, show_alert=True)
            return
        operation = parts[2]

        if operation == "q" and len(parts) == 5:
            group = {"a": "accepted", "i": "in_progress"}.get(parts[3])
            try:
                offset = int(parts[4])
            except ValueError:
                group = None
                offset = 0
            if group is None or offset < 0:
                await callback.answer(ADMIN_DISPATCH_STALE, show_alert=True)
                return
            await _show_queue(callback, delivery_request_repository, group, offset)
            return

        if operation == "v" and len(parts) == 6:
            request_id = parts[3]
            group = {"a": "accepted", "i": "in_progress"}.get(parts[4])
            try:
                offset = int(parts[5])
            except ValueError:
                group = None
                offset = 0
            if group is None or offset < 0:
                await callback.answer(ADMIN_DISPATCH_STALE, show_alert=True)
                return
            request = await delivery_request_repository.get_admin_dispatch_request(
                request_id, group
            )
            if request is None:
                await callback.answer(ADMIN_DISPATCH_STALE, show_alert=True)
                return
            customer_username = await telegram_username_resolver.resolve_display_username(
                request.customer_telegram_id,
            )
            courier_username = (
                await telegram_username_resolver.resolve_display_username(
                    request.assigned_courier_telegram_id
                )
                if request.assigned_courier_telegram_id is not None
                else "Not assigned"
            )
            detail = _format_dispatch_details(
                request,
                customer_username=customer_username,
                courier_username=courier_username,
            )
            if group == "accepted" and not courier_telegram_user_ids:
                detail = f"{detail}\n\n{ADMIN_DISPATCH_NO_COURIERS}"
            if isinstance(callback.message, Message):
                await callback.message.edit_text(
                    detail,
                    reply_markup=build_admin_dispatch_request_keyboard(
                        request,
                        request_group=group,
                        offset=offset,
                        courier_telegram_usernames=(
                            await telegram_username_resolver.resolve_display_usernames(
                                courier_telegram_user_ids
                            )
                            if group == "accepted"
                            else {}
                        ),
                    ),
                    parse_mode="HTML",
                )
            await callback.answer()
            return

        if operation == "a" and len(parts) == 5:
            request_id = parts[3]
            courier_id = int(parts[4])
            if courier_id not in courier_telegram_user_ids:
                await callback.answer(ADMIN_DISPATCH_STALE, show_alert=True)
                return
            assigned = await delivery_request_repository.assign_courier(
                request_id,
                callback.from_user.id,
                courier_id,
                idempotency_key=f"telegram:admin:{callback.id}",
            )
            if assigned is None:
                await callback.answer(ADMIN_DISPATCH_STALE, show_alert=True)
                return
            courier_username = await telegram_username_resolver.resolve_display_username(
                courier_id
            )
            if isinstance(callback.message, Message):
                await callback.message.edit_text(
                    format_message(
                        ADMIN_DISPATCH_ASSIGNED,
                        request_code=escape(assigned.reference_code),
                        courier_username=escape(courier_username),
                    ),
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                        InlineKeyboardButton(
                            text="View in progress",
                            callback_data=f"admin:d:v:{request_id}:i:0",
                        )
                    ]]),
                    parse_mode="HTML",
                )
            await callback.answer()
            return

        if operation == "r" and len(parts) == 4:
            request_id = parts[3]
            request = await delivery_request_repository.get_admin_dispatch_request(
                request_id, "in_progress"
            )
            if request is None or request.assigned_courier_telegram_id is None:
                await callback.answer(ADMIN_DISPATCH_STALE, show_alert=True)
                return
            if not courier_telegram_user_ids:
                if isinstance(callback.message, Message):
                    await callback.message.answer(ADMIN_DISPATCH_NO_COURIERS)
                await callback.answer()
                return
            if not courier_telegram_user_ids.difference({request.assigned_courier_telegram_id}):
                if isinstance(callback.message, Message):
                    await callback.message.answer(ADMIN_DISPATCH_NO_REPLACEMENT)
                await callback.answer()
                return
            await state.clear()
            await state.update_data(
                reassignment_request_id=request_id,
                expected_courier_telegram_id=request.assigned_courier_telegram_id,
            )
            await state.set_state(AdminStates.awaiting_reassignment_reason)
            if isinstance(callback.message, Message):
                await callback.message.answer(
                    format_message(
                        ADMIN_DISPATCH_REASSIGN_PROMPT,
                        request_code=request.reference_code,
                    )
                )
            await callback.answer()
            return

        if operation == "rt" and len(parts) == 4:
            courier_id = int(parts[3])
            data = await state.get_data()
            request_id = data.get("reassignment_request_id")
            expected_courier_id = data.get("expected_courier_telegram_id")
            reason = data.get("reassignment_reason")
            if (
                courier_id not in courier_telegram_user_ids
                or not isinstance(request_id, str)
                or not isinstance(expected_courier_id, int)
                or not isinstance(reason, str)
            ):
                await callback.answer(ADMIN_DISPATCH_STALE, show_alert=True)
                return
            if courier_id == expected_courier_id:
                await callback.answer(ADMIN_DISPATCH_SAME_COURIER, show_alert=True)
                return
            updated = await delivery_request_repository.reassign_courier(
                request_id,
                callback.from_user.id,
                expected_courier_id,
                courier_id,
                reason,
                idempotency_key=f"telegram:admin:{callback.id}",
            )
            await state.clear()
            if updated is None:
                await callback.answer(ADMIN_DISPATCH_STALE, show_alert=True)
                return
            courier_username = await telegram_username_resolver.resolve_display_username(
                courier_id
            )
            if isinstance(callback.message, Message):
                await callback.message.answer(
                    format_message(
                        ADMIN_DISPATCH_REASSIGNED,
                        request_code=escape(updated.reference_code),
                        courier_username=escape(courier_username),
                    ),
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                        InlineKeyboardButton(
                            text="View in progress",
                            callback_data=f"admin:d:v:{request_id}:i:0",
                        )
                    ]]),
                )
            await callback.answer()
            return

        await callback.answer(ADMIN_DISPATCH_STALE, show_alert=True)
    except (ValueError, TypeError):
        await callback.answer(ADMIN_DISPATCH_STALE, show_alert=True)
    except Exception:
        logger.exception("Administrator dispatch action failed")
        await callback.answer(ADMIN_DISPATCH_UNAVAILABLE, show_alert=True)


@router.message(AdminStates.awaiting_reassignment_reason, AdminFilter())
async def collect_reassignment_reason_handler(
    message: Message,
    state: FSMContext,
    courier_telegram_user_ids: frozenset[int],
    delivery_request_repository: DeliveryRequestRepository,
    telegram_username_resolver: TelegramUsernameResolver,
) -> None:
    reason = (message.text or "").strip()
    if not 3 <= len(reason) <= 500:
        await message.answer(OPERATION_REASON_INVALID)
        return
    if not courier_telegram_user_ids:
        await state.clear()
        await message.answer(ADMIN_DISPATCH_NO_COURIERS)
        return
    data = await state.get_data()
    request_id = data.get("reassignment_request_id")
    expected_courier_id = data.get("expected_courier_telegram_id")
    request = (
        await delivery_request_repository.get_admin_dispatch_request(request_id, "in_progress")
        if isinstance(request_id, str) else None
    )
    if (
        request is None
        or request.assigned_courier_telegram_id != expected_courier_id
    ):
        await state.clear()
        await message.answer(ADMIN_DISPATCH_STALE)
        return
    replacement_ids = courier_telegram_user_ids.difference({request.assigned_courier_telegram_id})
    if not replacement_ids:
        await state.clear()
        await message.answer(ADMIN_DISPATCH_NO_REPLACEMENT)
        return
    await state.update_data(reassignment_reason=reason)
    await state.set_state(AdminStates.awaiting_reassignment_courier)
    replacement_usernames = await telegram_username_resolver.resolve_display_usernames(
        replacement_ids
    )
    await message.answer(
        format_message(
            ADMIN_DISPATCH_REASSIGN_CHOOSE,
            request_code=escape(request.reference_code),
        ),
        reply_markup=build_admin_dispatch_reassignment_keyboard(replacement_usernames),
        parse_mode="HTML",
    )
