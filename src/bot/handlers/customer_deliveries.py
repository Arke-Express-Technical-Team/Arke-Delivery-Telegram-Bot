"""Customer-facing active delivery, detail, and history handlers."""

import logging
from datetime import UTC, datetime
from html import escape
from zoneinfo import ZoneInfo

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from bot.keyboards.customer_deliveries import (
    PAGE_SIZE,
    build_customer_delivery_detail_keyboard,
    build_customer_delivery_list_keyboard,
)
from bot.keyboards.delivery import build_review_keyboard
from bot.messages import (
    CUSTOMER_ACTIVE_DELIVERIES_TITLE_TEMPLATE,
    CUSTOMER_DELIVERY_CARD_TEMPLATE,
    CUSTOMER_DELIVERY_DETAILS_TEMPLATE,
    CUSTOMER_DELIVERY_EMPTY_ACTIVE_MESSAGE,
    CUSTOMER_DELIVERY_EMPTY_HISTORY_MESSAGE,
    CUSTOMER_DELIVERY_HISTORY_TITLE_TEMPLATE,
    CUSTOMER_DELIVERY_LIST_UNAVAILABLE_MESSAGE,
    CUSTOMER_DELIVERY_NEXT_STEP_MESSAGES,
    CUSTOMER_DELIVERY_NOT_FOUND_MESSAGE,
    CUSTOMER_DELIVERY_PAYMENT_LABELS,
    CUSTOMER_DELIVERY_REPEAT_UNAVAILABLE_MESSAGE,
    CUSTOMER_DELIVERY_STATUS_LABELS,
    CUSTOMER_DELIVERY_TIMELINE_NOT_RECORDED_LABEL,
    REVIEW_PROMPT,
    REVIEW_SUMMARY_TEMPLATE,
    format_message,
)
from bot.states.delivery import DeliveryRequestStates
from models.delivery import (
    CustomerDeliveryRequest,
    CustomerDeliveryRequestPage,
    DeliveryRequestStatus,
    ManualArrangementRequiredError,
)
from services.contracts import DeliveryRequestRepository, LocationProvider
from services.delivery_service import DeliveryService
from services.validation import InvalidLocationError, resolve_location

logger = logging.getLogger(__name__)
router = Router(name="customer_deliveries")
LAGOS_TIMEZONE = ZoneInfo("Africa/Lagos")


def _format_timestamp(value: datetime | None) -> str:
    if value is None:
        return CUSTOMER_DELIVERY_TIMELINE_NOT_RECORDED_LABEL
    timestamp = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    formatted = timestamp.astimezone(LAGOS_TIMEZONE).strftime(
        "%d %b %Y, %I:%M %p WAT"
    )
    return escape(formatted)


def _payment_label(request: CustomerDeliveryRequest) -> str:
    return CUSTOMER_DELIVERY_PAYMENT_LABELS.get(
        request.payment_status.value,
        CUSTOMER_DELIVERY_TIMELINE_NOT_RECORDED_LABEL,
    )


def _status_label(request: CustomerDeliveryRequest) -> str:
    return CUSTOMER_DELIVERY_STATUS_LABELS.get(
        request.status.value,
        escape(request.status.value.replace("_", " ").title()),
    )


def _format_delivery_card(request: CustomerDeliveryRequest) -> str:
    return format_message(
        CUSTOMER_DELIVERY_CARD_TEMPLATE,
        request_code=escape(request.reference_code),
        pickup_name=escape(request.pickup.name),
        dropoff_name=escape(request.dropoff.name),
        status=escape(_status_label(request)),
        payment_status=escape(_payment_label(request)),
        currency=escape(request.price.currency),
        amount=request.price.amount,
    )


def _format_delivery_details(request: CustomerDeliveryRequest) -> str:
    status_key = (
        "awaiting_confirmation"
        if request.status is DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION
        else request.status.value
    )
    return format_message(
        CUSTOMER_DELIVERY_DETAILS_TEMPLATE,
        request_code=escape(request.reference_code),
        pickup_name=escape(request.pickup.name),
        dropoff_name=escape(request.dropoff.name),
        currency=escape(request.price.currency),
        amount=request.price.amount,
        payment_status=escape(_payment_label(request)),
        status=escape(_status_label(request)),
        next_step=escape(CUSTOMER_DELIVERY_NEXT_STEP_MESSAGES[status_key]),
        created_at=_format_timestamp(request.created_at),
        paid_at=_format_timestamp(request.paid_at),
        accepted_at=_format_timestamp(request.accepted_at),
        in_progress_at=_format_timestamp(request.in_progress_at),
        assigned_at=_format_timestamp(request.assigned_at),
        delivery_reported_at=_format_timestamp(request.delivery_reported_at),
        completed_at=_format_timestamp(request.completed_at),
        cancelled_at=_format_timestamp(request.cancelled_at),
    )


def _build_delivery_list(
    page: CustomerDeliveryRequestPage,
    *,
    request_group: str,
    offset: int,
) -> tuple[str, InlineKeyboardMarkup]:
    if request_group == "history":
        title = format_message(
            CUSTOMER_DELIVERY_HISTORY_TITLE_TEMPLATE,
            completed=page.completed_count,
            cancelled=page.cancelled_count,
        )
        empty_message = CUSTOMER_DELIVERY_EMPTY_HISTORY_MESSAGE
    else:
        title = format_message(
            CUSTOMER_ACTIVE_DELIVERIES_TITLE_TEMPLATE,
            total=page.total,
        )
        empty_message = CUSTOMER_DELIVERY_EMPTY_ACTIVE_MESSAGE

    if page.requests:
        body = "\n\n".join(_format_delivery_card(request) for request in page.requests)
        text = f"{title}\n\n{body}"
    else:
        text = empty_message

    keyboard = build_customer_delivery_list_keyboard(
        page,
        request_group=request_group,
        offset=offset,
    )
    return text, keyboard


async def _show_delivery_list(
    callback: CallbackQuery,
    repository: DeliveryRequestRepository,
    *,
    request_group: str,
    offset: int,
) -> None:
    safe_offset = max(0, offset)
    try:
        if request_group == "history":
            page = await repository.list_history_for_customer(
                callback.from_user.id,
                limit=PAGE_SIZE,
                offset=safe_offset,
            )
        else:
            page = await repository.list_active_for_customer(
                callback.from_user.id,
                limit=PAGE_SIZE,
                offset=safe_offset,
            )
        if safe_offset >= page.total and page.total > 0:
            safe_offset = ((page.total - 1) // PAGE_SIZE) * PAGE_SIZE
            if request_group == "history":
                page = await repository.list_history_for_customer(
                    callback.from_user.id,
                    limit=PAGE_SIZE,
                    offset=safe_offset,
                )
            else:
                page = await repository.list_active_for_customer(
                    callback.from_user.id,
                    limit=PAGE_SIZE,
                    offset=safe_offset,
                )
    except Exception:
        logger.exception("Could not load customer delivery list")
        await callback.answer(CUSTOMER_DELIVERY_LIST_UNAVAILABLE_MESSAGE, show_alert=True)
        return

    text, keyboard = _build_delivery_list(
        page,
        request_group=request_group,
        offset=safe_offset,
    )
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
        except TelegramBadRequest as exc:
            if "message is not modified" not in exc.message.lower():
                await callback.message.answer(text, reply_markup=keyboard, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "deliveries:open")
async def open_customer_deliveries_handler(
    callback: CallbackQuery,
    delivery_request_repository: DeliveryRequestRepository,
) -> None:
    await _show_delivery_list(
        callback,
        delivery_request_repository,
        request_group="active",
        offset=0,
    )


@router.callback_query(F.data.startswith("deliveries:list:"))
async def customer_delivery_list_handler(
    callback: CallbackQuery,
    delivery_request_repository: DeliveryRequestRepository,
) -> None:
    parts = (callback.data or "").split(":")
    if len(parts) != 4 or parts[2] not in {"active", "history"}:
        await callback.answer(CUSTOMER_DELIVERY_NOT_FOUND_MESSAGE, show_alert=True)
        return
    try:
        offset = max(0, int(parts[3]))
    except ValueError:
        await callback.answer(CUSTOMER_DELIVERY_NOT_FOUND_MESSAGE, show_alert=True)
        return
    await _show_delivery_list(
        callback,
        delivery_request_repository,
        request_group=parts[2],
        offset=offset,
    )


@router.callback_query(F.data.startswith("deliveries:view:"))
async def customer_delivery_details_handler(
    callback: CallbackQuery,
    delivery_request_repository: DeliveryRequestRepository,
    owner_telegram_username: str,
) -> None:
    parts = (callback.data or "").split(":")
    if len(parts) != 5 or parts[3] not in {"active", "history"}:
        await callback.answer(CUSTOMER_DELIVERY_NOT_FOUND_MESSAGE, show_alert=True)
        return
    request_id = parts[2]
    try:
        offset = max(0, int(parts[4]))
        request = await delivery_request_repository.get_for_customer(
            request_id,
            callback.from_user.id,
        )
    except Exception:
        logger.exception("Could not load customer delivery details")
        await callback.answer(CUSTOMER_DELIVERY_LIST_UNAVAILABLE_MESSAGE, show_alert=True)
        return

    if request is None:
        await callback.answer(CUSTOMER_DELIVERY_NOT_FOUND_MESSAGE, show_alert=True)
        return
    if isinstance(callback.message, Message):
        details = _format_delivery_details(request)
        keyboard = build_customer_delivery_detail_keyboard(
            request,
            request_group=parts[3],
            offset=offset,
            owner_telegram_username=owner_telegram_username,
        )
        try:
            await callback.message.edit_text(
                details,
                reply_markup=keyboard,
                parse_mode="HTML",
            )
        except TelegramBadRequest as exc:
            if "message is not modified" not in exc.message.lower():
                await callback.message.answer(
                    details,
                    reply_markup=keyboard,
                    parse_mode="HTML",
                )
    await callback.answer()


@router.callback_query(F.data.startswith("deliveries:repeat:"))
async def repeat_customer_delivery_handler(
    callback: CallbackQuery,
    state: FSMContext,
    delivery_request_repository: DeliveryRequestRepository,
    location_provider: LocationProvider,
    delivery_service: DeliveryService,
) -> None:
    request_id = (callback.data or "").removeprefix("deliveries:repeat:")
    try:
        previous = await delivery_request_repository.get_for_customer(
            request_id,
            callback.from_user.id,
        )
        if previous is None or previous.status not in {
            DeliveryRequestStatus.COMPLETED,
            DeliveryRequestStatus.CANCELLED,
        }:
            await callback.answer(CUSTOMER_DELIVERY_NOT_FOUND_MESSAGE, show_alert=True)
            return
        pickup = await resolve_location(location_provider, previous.pickup.id)
        dropoff = await resolve_location(location_provider, previous.dropoff.id)
        prepared = await delivery_service.prepare_request(pickup, dropoff)
    except (InvalidLocationError, ManualArrangementRequiredError):
        prepared = None
    except Exception:
        logger.exception("Could not prepare a repeat customer delivery")
        await callback.answer(CUSTOMER_DELIVERY_REPEAT_UNAVAILABLE_MESSAGE, show_alert=True)
        return

    if prepared is None:
        await callback.answer(CUSTOMER_DELIVERY_REPEAT_UNAVAILABLE_MESSAGE, show_alert=True)
        return

    await state.clear()
    await state.update_data(pickup_id=pickup.id, dropoff_id=dropoff.id)
    await state.set_state(DeliveryRequestStates.awaiting_confirmation)
    summary = format_message(
        REVIEW_SUMMARY_TEMPLATE,
        review_prompt=REVIEW_PROMPT,
        pickup_name=prepared.pickup.name,
        dropoff_name=prepared.dropoff.name,
        currency=prepared.price.currency,
        amount=prepared.price.amount,
    )
    if isinstance(callback.message, Message):
        await callback.message.answer(summary, reply_markup=build_review_keyboard())
    await callback.answer()
