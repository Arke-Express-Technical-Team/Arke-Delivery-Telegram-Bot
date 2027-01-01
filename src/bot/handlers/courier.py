"""Courier work queue, delivery handoff, and exception handlers."""

import logging
from datetime import UTC, datetime
from html import escape
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.filters.courier import CourierFilter
from bot.keyboards.courier import (
    build_courier_detail_keyboard,
    build_courier_queue_keyboard,
    build_courier_start_keyboard,
)
from bot.messages import (
    COURIER_ACCESS_DENIED,
    COURIER_ACTION_UNAVAILABLE,
    COURIER_ACTIVE_EMPTY,
    COURIER_ACTIVE_TITLE,
    COURIER_HISTORY_EMPTY,
    COURIER_HISTORY_TITLE,
    COURIER_REPORTED,
    COURIER_REQUEST_CARD,
    COURIER_REQUEST_DETAILS,
    COURIER_UNABLE_PROMPT,
    COURIER_UNABLE_RECEIVED,
    OPERATION_REASON_INVALID,
    format_message,
)
from bot.states.delivery import CourierStates
from models.delivery import (
    CourierDeliveryRequest,
    CourierDeliveryRequestPage,
    DeliveryRequestStatus,
)
from services.contracts import DeliveryRequestRepository

logger = logging.getLogger(__name__)
router = Router(name="courier")
PAGE_SIZE = 5
LAGOS_TIMEZONE = ZoneInfo("Africa/Lagos")


def _timestamp(value: datetime | None) -> str:
    if value is None:
        return "Not recorded"
    timestamp = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    return timestamp.astimezone(LAGOS_TIMEZONE).strftime("%d %b %Y, %I:%M %p WAT")


def _format_courier_details(request: CourierDeliveryRequest) -> str:
    return format_message(
        COURIER_REQUEST_DETAILS,
        request_code=escape(request.reference_code),
        pickup_name=escape(request.pickup.name),
        dropoff_name=escape(request.dropoff.name),
        currency=escape(request.price.currency),
        amount=request.price.amount,
        status=escape(request.status.value.replace("_", " ").title()),
        assigned_at=escape(_timestamp(request.assigned_at)),
        delivery_reported_at=escape(_timestamp(request.delivery_reported_at)),
    )


def _format_courier_queue(page: CourierDeliveryRequestPage, request_group: str) -> str:
    title = format_message(
        COURIER_ACTIVE_TITLE if request_group == "active" else COURIER_HISTORY_TITLE,
        total=page.total,
    )
    empty = COURIER_ACTIVE_EMPTY if request_group == "active" else COURIER_HISTORY_EMPTY
    if not page.requests:
        return f"{title}\n\n{empty}"
    cards = "\n\n".join(
        format_message(
            COURIER_REQUEST_CARD,
            request_code=escape(request.reference_code),
            pickup_name=escape(request.pickup.name),
            dropoff_name=escape(request.dropoff.name),
            status=escape(request.status.value.replace("_", " ").title()),
            currency=escape(request.price.currency),
            amount=request.price.amount,
        )
        for request in page.requests
    )
    return f"{title}\n\n{cards}"


async def _show_courier_queue(
    callback: CallbackQuery,
    repository: DeliveryRequestRepository,
    request_group: str,
    offset: int,
) -> None:
    if request_group == "active":
        page = await repository.list_active_for_courier(
            callback.from_user.id, limit=PAGE_SIZE, offset=max(0, offset)
        )
    else:
        page = await repository.list_history_for_courier(
            callback.from_user.id, limit=PAGE_SIZE, offset=max(0, offset)
        )
    safe_offset = max(0, offset)
    if safe_offset >= page.total and page.total:
        safe_offset = ((page.total - 1) // PAGE_SIZE) * PAGE_SIZE
        if request_group == "active":
            page = await repository.list_active_for_courier(
                callback.from_user.id, limit=PAGE_SIZE, offset=safe_offset
            )
        else:
            page = await repository.list_history_for_courier(
                callback.from_user.id, limit=PAGE_SIZE, offset=safe_offset
            )
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            _format_courier_queue(page, request_group),
            reply_markup=build_courier_queue_keyboard(
                page, request_group=request_group, offset=safe_offset, page_size=PAGE_SIZE
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("courier:"), CourierFilter())
async def courier_action_handler(
    callback: CallbackQuery,
    state: FSMContext,
    delivery_request_repository: DeliveryRequestRepository,
    admin_telegram_user_ids: frozenset[int],
) -> None:
    parts = (callback.data or "").split(":")
    try:
        if len(parts) == 2 and parts[1] == "home":
            if isinstance(callback.message, Message):
                from bot.messages import COURIER_WELCOME
                await callback.message.edit_text(
                    COURIER_WELCOME,
                    reply_markup=build_courier_start_keyboard(),
                    parse_mode="HTML",
                )
            await callback.answer()
            return
        if len(parts) == 4 and parts[1] == "queue":
            group = parts[2]
            if group not in {"active", "history"}:
                await callback.answer(COURIER_ACTION_UNAVAILABLE, show_alert=True)
                return
            offset = int(parts[3])
            if offset < 0:
                await callback.answer(COURIER_ACTION_UNAVAILABLE, show_alert=True)
                return
            await _show_courier_queue(
                callback, delivery_request_repository, group, offset
            )
            return
        if len(parts) == 5 and parts[1] == "view":
            request_id, group = parts[2], parts[3]
            offset = int(parts[4])
            if group not in {"active", "history"} or offset < 0:
                await callback.answer(COURIER_ACTION_UNAVAILABLE, show_alert=True)
                return
            request = await delivery_request_repository.get_for_courier(
                request_id, callback.from_user.id
            )
            if request is None or (
                group == "history" and request.status is not DeliveryRequestStatus.COMPLETED
            ) or (
                group == "active" and request.status not in {
                    DeliveryRequestStatus.IN_PROGRESS,
                    DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION,
                }
            ):
                await callback.answer(COURIER_ACTION_UNAVAILABLE, show_alert=True)
                return
            if isinstance(callback.message, Message):
                await callback.message.edit_text(
                    _format_courier_details(request),
                    reply_markup=build_courier_detail_keyboard(
                        request, request_group=group, offset=offset
                    ),
                    parse_mode="HTML",
                )
            await callback.answer()
            return
        if len(parts) == 3 and parts[1] == "report":
            request_id = parts[2]
            request = await delivery_request_repository.report_delivery(
                request_id,
                callback.from_user.id,
                idempotency_key=f"telegram:courier:{callback.id}",
            )
            if request is None:
                current = await delivery_request_repository.get_for_courier(
                    request_id, callback.from_user.id
                )
                if (
                    current is None
                    or current.status
                    is not DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION
                ):
                    await callback.answer(COURIER_ACTION_UNAVAILABLE, show_alert=True)
                    return
                request = current
            if isinstance(callback.message, Message):
                await callback.message.edit_text(
                    format_message(COURIER_REPORTED, request_code=escape(request.reference_code)),
                    reply_markup=build_courier_start_keyboard(),
                )
            await callback.answer()
            return
        if len(parts) == 3 and parts[1] == "unable":
            request_id = parts[2]
            request = await delivery_request_repository.get_for_courier(
                request_id, callback.from_user.id
            )
            if request is None or request.status is not DeliveryRequestStatus.IN_PROGRESS:
                await callback.answer(COURIER_ACTION_UNAVAILABLE, show_alert=True)
                return
            await state.clear()
            await state.update_data(exception_request_id=request_id)
            await state.set_state(CourierStates.awaiting_inability_reason)
            if isinstance(callback.message, Message):
                await callback.message.answer(
                    format_message(COURIER_UNABLE_PROMPT, request_code=request.reference_code)
                )
            await callback.answer()
            return
        await callback.answer(COURIER_ACTION_UNAVAILABLE, show_alert=True)
    except (ValueError, TypeError):
        await callback.answer(COURIER_ACTION_UNAVAILABLE, show_alert=True)
    except Exception:
        logger.exception("Courier action failed")
        await callback.answer(COURIER_ACTION_UNAVAILABLE, show_alert=True)


@router.message(CourierStates.awaiting_inability_reason, CourierFilter())
async def collect_courier_inability_reason_handler(
    message: Message,
    state: FSMContext,
    delivery_request_repository: DeliveryRequestRepository,
    admin_telegram_user_ids: frozenset[int],
) -> None:
    reason = (message.text or "").strip()
    if not 3 <= len(reason) <= 500:
        await message.answer(OPERATION_REASON_INVALID)
        return
    data = await state.get_data()
    request_id = data.get("exception_request_id")
    if not isinstance(request_id, str):
        await state.clear()
        await message.answer(COURIER_ACTION_UNAVAILABLE)
        return
    try:
        reported = await delivery_request_repository.report_courier_unable_to_deliver(
            request_id,
            message.from_user.id if message.from_user else 0,
            reason,
            tuple(sorted(admin_telegram_user_ids)),
            idempotency_key=(
                f"telegram:courier:{message.chat.id}:"
                f"{message.from_user.id if message.from_user else 0}:{message.message_id}"
            ),
        )
        await state.clear()
        if not reported:
            await message.answer(COURIER_ACTION_UNAVAILABLE)
            return
        current = await delivery_request_repository.get_for_courier(
            request_id, message.from_user.id if message.from_user else 0
        )
        request_code = current.reference_code if current else request_id
        await message.answer(
            format_message(COURIER_UNABLE_RECEIVED, request_code=escape(request_code))
        )
    except Exception:
        logger.exception("Courier inability-to-deliver report failed")
        await message.answer(COURIER_ACTION_UNAVAILABLE)


@router.callback_query(F.data.startswith("courier:"))
async def reject_unauthorized_courier_callback(callback: CallbackQuery) -> None:
    await callback.answer(COURIER_ACCESS_DENIED, show_alert=True)
