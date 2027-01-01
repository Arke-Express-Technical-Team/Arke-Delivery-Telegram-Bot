"""Customer actions for receipt confirmation and delivery problem reports."""

import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.messages import (
    CUSTOMER_DELIVERY_ACTION_STALE,
    CUSTOMER_DELIVERY_CONFIRMED,
    CUSTOMER_DELIVERY_PROBLEM_PROMPT,
    CUSTOMER_DELIVERY_PROBLEM_RECEIVED,
    OPERATION_REASON_INVALID,
    format_message,
)
from bot.states.delivery import CustomerDeliveryStates
from models.delivery import DeliveryRequestStatus
from services.contracts import DeliveryRequestRepository
from services.operations_contracts import OperationsRepository

logger = logging.getLogger(__name__)
router = Router(name="customer_delivery_actions")


@router.callback_query(F.data.startswith("deliveries:confirm:"))
async def confirm_customer_delivery_handler(
    callback: CallbackQuery,
    delivery_request_repository: DeliveryRequestRepository,
    admin_telegram_user_ids: frozenset[int],
) -> None:
    request_id = (callback.data or "").removeprefix("deliveries:confirm:")
    try:
        request = await delivery_request_repository.confirm_delivery(
            request_id,
            callback.from_user.id,
            tuple(sorted(admin_telegram_user_ids)),
            idempotency_key=f"telegram:customer:{callback.id}",
        )
        if request is None or request.status is not DeliveryRequestStatus.COMPLETED:
            await callback.answer(CUSTOMER_DELIVERY_ACTION_STALE, show_alert=True)
            return
        if isinstance(callback.message, Message):
            await callback.message.edit_text(
                format_message(
                    CUSTOMER_DELIVERY_CONFIRMED,
                    request_code=request.reference_code,
                )
            )
        await callback.answer()
    except Exception:
        logger.exception("Customer receipt confirmation failed")
        await callback.answer(CUSTOMER_DELIVERY_ACTION_STALE, show_alert=True)


@router.callback_query(F.data.startswith("deliveries:problem:"))
async def start_customer_delivery_problem_handler(
    callback: CallbackQuery,
    state: FSMContext,
    delivery_request_repository: DeliveryRequestRepository,
) -> None:
    request_id = (callback.data or "").removeprefix("deliveries:problem:")
    try:
        request = await delivery_request_repository.get_for_customer(
            request_id, callback.from_user.id
        )
        if (
            request is None
            or request.status in {
                DeliveryRequestStatus.COMPLETED,
                DeliveryRequestStatus.CANCELLED,
            }
        ):
            await callback.answer(CUSTOMER_DELIVERY_ACTION_STALE, show_alert=True)
            return
        await state.clear()
        await state.update_data(problem_request_id=request_id)
        await state.set_state(CustomerDeliveryStates.awaiting_problem_reason)
        if isinstance(callback.message, Message):
            await callback.message.answer(
                format_message(
                    CUSTOMER_DELIVERY_PROBLEM_PROMPT,
                    request_code=request.reference_code,
                )
            )
        await callback.answer()
    except Exception:
        logger.exception("Could not start customer delivery problem report")
        await callback.answer(CUSTOMER_DELIVERY_ACTION_STALE, show_alert=True)


@router.message(CustomerDeliveryStates.awaiting_problem_reason)
async def collect_customer_delivery_problem_handler(
    message: Message,
    state: FSMContext,
    delivery_request_repository: DeliveryRequestRepository,
    admin_telegram_user_ids: frozenset[int],
    operations_repository: OperationsRepository | None = None,
) -> None:
    reason = (message.text or "").strip()
    if not 3 <= len(reason) <= 500:
        await message.answer(OPERATION_REASON_INVALID)
        return
    data = await state.get_data()
    request_id = data.get("problem_request_id")
    if not isinstance(request_id, str) or message.from_user is None:
        await state.clear()
        await message.answer(CUSTOMER_DELIVERY_ACTION_STALE)
        return
    try:
        idempotency_key = (
            f"telegram:customer:{message.chat.id}:"
            f"{message.from_user.id}:{message.message_id}"
        )
        issue_reference = "pending"
        if operations_repository is not None:
            issue = await operations_repository.create_customer_delivery_support_issue(
                request_id,
                message.from_user.id,
                reason,
                tuple(sorted(admin_telegram_user_ids)),
                idempotency_key=idempotency_key,
            )
            reported = issue is not None
            if issue is not None:
                issue_reference = str(issue.get("reference_code", "pending"))
        else:
            # Keep the Phase 2 repository operation available to isolated legacy tests.
            reported = await delivery_request_repository.report_customer_delivery_problem(
                request_id,
                message.from_user.id,
                reason,
                tuple(sorted(admin_telegram_user_ids)),
                idempotency_key=idempotency_key,
            )
        await state.clear()
        if not reported:
            await message.answer(CUSTOMER_DELIVERY_ACTION_STALE)
            return
        request = await delivery_request_repository.get_for_customer(
            request_id, message.from_user.id
        )
        request_code = request.reference_code if request else request_id
        await message.answer(
            format_message(
                CUSTOMER_DELIVERY_PROBLEM_RECEIVED,
                request_code=request_code,
                issue_reference=issue_reference,
            )
        )
    except Exception:
        logger.exception("Customer delivery problem report failed")
        await message.answer(CUSTOMER_DELIVERY_ACTION_STALE)
