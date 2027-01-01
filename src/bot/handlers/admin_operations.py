"""Administrator operations dashboard and delivery exception handling."""

import logging
from html import escape
from typing import Any

from aiogram import F, Router
from aiogram.types import CallbackQuery, Message

from bot.filters.admin import AdminFilter
from bot.keyboards.admin_operations import (
    PAGE_SIZE,
    build_exception_detail_keyboard,
    build_exceptions_keyboard,
    build_operations_dashboard_keyboard,
)
from bot.messages import (
    ADMIN_DISPATCH_UNAVAILABLE,
    ADMIN_OPERATIONS_DASHBOARD_TITLE,
    ADMIN_OPERATIONS_EMPTY_EXCEPTIONS,
    ADMIN_OPERATIONS_EMPTY_REQUESTS,
    ADMIN_OPERATIONS_EXCEPTIONS_TITLE,
    ADMIN_OPERATIONS_ISSUE_DETAILS,
    ADMIN_OPERATIONS_RECENT_ACTIVITY_TITLE,
    ADMIN_OPERATIONS_RESOLUTION_PROMPT,
    ADMIN_OPERATIONS_RESOLUTION_SAVED,
)
from bot.states.delivery import AdminStates
from services.operations_contracts import OperationsRepository
from services.telegram_username_service import TelegramUsernameResolver

logger = logging.getLogger(__name__)
router = Router(name="admin_operations")

STATUS_LABELS = {
    "paid": "Paid · awaiting review",
    "accepted": "Accepted · awaiting courier assignment",
    "in_progress": "In progress",
    "awaiting_customer_confirmation": "Awaiting customer confirmation",
    "completed": "Completed",
}


def _safe_int(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


async def _render_dashboard(
    data: dict[str, Any],
    *,
    status: str,
    offset: int,
    resolver: TelegramUsernameResolver,
) -> tuple[str, Any]:
    counts = data.get("counts")
    counts = counts if isinstance(counts, dict) else {}
    requests = data.get("requests")
    requests = requests if isinstance(requests, list) else []
    activity = data.get("recent_activity")
    activity = activity if isinstance(activity, list) else []

    lines = [
        ADMIN_OPERATIONS_DASHBOARD_TITLE,
        "",
        "<b>Current workload</b>",
        " · ".join(
            f"{label}: <b>{_safe_int(counts.get(key))}</b>"
            for key, label in (
                ("paid", "Paid"),
                ("accepted", "Accepted"),
                ("in_progress", "In progress"),
                ("awaiting_customer_confirmation", "Awaiting confirmation"),
                ("completed", "Completed"),
            )
        ),
        "",
        f"<b>{escape(STATUS_LABELS[status])}</b> · {data.get('total', 0)} request(s)",
    ]

    for request in requests:
        if not isinstance(request, dict):
            continue
        courier_id = request.get("assigned_courier_telegram_id")
        courier_label = "Not assigned"
        if isinstance(courier_id, int) and not isinstance(courier_id, bool) and courier_id > 0:
            courier_label = await resolver.resolve_display_username(courier_id)
        lines.extend([
            "",
            f"<b>{escape(str(request.get('reference_code', 'Delivery request')))}</b>",
            f"{escape(str(request.get('pickup_location_name', 'Unknown')))} → "
            f"{escape(str(request.get('dropoff_location_name', 'Unknown')))}",
            f"Assigned courier: {escape(courier_label)}",
            "Payment: "
            f"{escape(str(request.get('payment_status', 'unknown')).replace('_', ' ').title())}",
        ])

    if not requests:
        lines.extend(["", ADMIN_OPERATIONS_EMPTY_REQUESTS])

    lines.extend(["", ADMIN_OPERATIONS_RECENT_ACTIVITY_TITLE])
    if activity:
        for event in activity[:5]:
            if not isinstance(event, dict):
                continue
            event_type = str(event.get("event_type", "operation")).replace("_", " ").title()
            reference = str(event.get("request_reference", "Delivery request"))
            actor_role = str(event.get("actor_role", "system")).title()
            reason = event.get("reason")
            line = f"• {escape(event_type)} · {escape(reference)} · {escape(actor_role)}"
            if isinstance(reason, str) and reason.strip():
                line += f"\n  {escape(reason.strip()[:120])}"
            lines.append(line)
    else:
        lines.append("No recent operational activity.")

    keyboard = build_operations_dashboard_keyboard(
        counts,
        status=status,
        offset=offset,
        total=_safe_int(data.get("total")),
        request_count=len(requests),
    )
    return "\n".join(lines), keyboard


async def _show_dashboard(
    callback: CallbackQuery,
    repository: OperationsRepository,
    resolver: TelegramUsernameResolver,
    *,
    status: str,
    offset: int,
) -> None:
    data = await repository.get_admin_operations_dashboard(
        status, limit=PAGE_SIZE, offset=max(0, offset)
    )
    safe_offset = max(0, offset)
    total = _safe_int(data.get("total"))
    if total and safe_offset >= total:
        safe_offset = ((total - 1) // PAGE_SIZE) * PAGE_SIZE
        data = await repository.get_admin_operations_dashboard(
            status, limit=PAGE_SIZE, offset=safe_offset
        )
    text, keyboard = await _render_dashboard(
        data,
        status=status,
        offset=safe_offset,
        resolver=resolver,
    )
    if isinstance(callback.message, Message):
        await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("admin:ops:"), AdminFilter())
async def admin_operations_action_handler(
    callback: CallbackQuery,
    state: Any,
    operations_repository: OperationsRepository,
    telegram_username_resolver: TelegramUsernameResolver,
) -> None:
    parts = (callback.data or "").split(":")
    try:
        if len(parts) == 3 and parts[2] == "home":
            await _show_dashboard(
                callback,
                operations_repository,
                telegram_username_resolver,
                status="paid",
                offset=0,
            )
            return

        if len(parts) == 5 and parts[2] == "status":
            status = parts[3]
            if status not in STATUS_LABELS:
                await callback.answer(ADMIN_DISPATCH_UNAVAILABLE, show_alert=True)
                return
            try:
                offset = int(parts[4])
            except ValueError:
                await callback.answer(ADMIN_DISPATCH_UNAVAILABLE, show_alert=True)
                return
            if offset < 0:
                await callback.answer(ADMIN_DISPATCH_UNAVAILABLE, show_alert=True)
                return
            await _show_dashboard(
                callback,
                operations_repository,
                telegram_username_resolver,
                status=status,
                offset=offset,
            )
            return

        if len(parts) == 4 and parts[2] == "exceptions":
            try:
                offset = int(parts[3])
            except ValueError:
                await callback.answer(ADMIN_DISPATCH_UNAVAILABLE, show_alert=True)
                return
            if offset < 0:
                await callback.answer(ADMIN_DISPATCH_UNAVAILABLE, show_alert=True)
                return
            page = await operations_repository.list_admin_delivery_exceptions(
                limit=PAGE_SIZE, offset=offset
            )
            issues = page.get("issues", [])
            total = _safe_int(page.get("total"))
            if offset >= total and total:
                offset = ((total - 1) // PAGE_SIZE) * PAGE_SIZE
                page = await operations_repository.list_admin_delivery_exceptions(
                    limit=PAGE_SIZE, offset=offset
                )
                issues = page.get("issues", [])
                total = _safe_int(page.get("total"))
            title = ADMIN_OPERATIONS_EXCEPTIONS_TITLE.format(total=total)
            body = "\n\n".join(
                f"<b>{escape(str(issue.get('reference_code', 'Support issue')))}</b> · "
                f"{escape(str(issue.get('issue_type', '')).replace('_', ' ').title())}\n"
                f"{escape(str(issue.get('request_reference_code', '')))} · "
                f"{escape(str(issue.get('description', ''))[:180])}"
                for issue in issues if isinstance(issue, dict)
            ) or ADMIN_OPERATIONS_EMPTY_EXCEPTIONS
            if isinstance(callback.message, Message):
                await callback.message.edit_text(
                    f"{title}\n\n{body}",
                    reply_markup=build_exceptions_keyboard(
                        [issue for issue in issues if isinstance(issue, dict)],
                        offset=offset,
                        total=total,
                    ),
                    parse_mode="HTML",
                )
            await callback.answer()
            return

        if len(parts) == 4 and parts[2] == "issue":
            issue_id = parts[3]
            issue = await operations_repository.get_admin_delivery_support_issue(issue_id)
            if issue is None:
                await callback.answer(ADMIN_DISPATCH_UNAVAILABLE, show_alert=True)
                return
            issue_type = str(issue.get("issue_type", "")).replace("_", " ").title()
            status_label = str(issue.get("status", "open")).title()
            resolution = issue.get("resolution")
            resolution_line = (
                f"Resolution: {escape(str(resolution))}"
                if isinstance(resolution, str) and resolution.strip()
                else "No resolution recorded."
            )
            text = ADMIN_OPERATIONS_ISSUE_DETAILS.format(
                issue_reference=escape(str(issue.get("reference_code", "Support issue"))),
                issue_type=escape(issue_type),
                issue_status=escape(status_label),
                request_code=escape(str(issue.get("request_reference_code", "Unknown"))),
                pickup_name=escape(str(issue.get("pickup_location_name", "Unknown"))),
                dropoff_name=escape(str(issue.get("dropoff_location_name", "Unknown"))),
                delivery_status=escape(
                    str(issue.get("delivery_status", "unknown")).replace("_", " ").title()
                ),
                description=escape(str(issue.get("description", ""))),
                resolution_line=resolution_line,
            )
            if isinstance(callback.message, Message):
                await callback.message.edit_text(
                    text,
                    reply_markup=build_exception_detail_keyboard(
                        issue_id,
                        is_open=issue.get("status") == "open",
                    ),
                    parse_mode="HTML",
                )
            await callback.answer()
            return

        if len(parts) == 4 and parts[2] == "resolve":
            issue = await operations_repository.get_admin_delivery_support_issue(parts[3])
            if issue is None or issue.get("status") != "open":
                await callback.answer(ADMIN_DISPATCH_UNAVAILABLE, show_alert=True)
                return
            await state.clear()
            await state.update_data(
                support_issue_id=parts[3],
                support_issue_reference=issue.get("reference_code", "Support issue"),
            )
            await state.set_state(AdminStates.awaiting_exception_resolution)
            if isinstance(callback.message, Message):
                await callback.message.answer(
                    ADMIN_OPERATIONS_RESOLUTION_PROMPT.format(
                        issue_reference=escape(str(issue.get("reference_code", "Support issue")))
                    ),
                    parse_mode="HTML",
                )
            await callback.answer()
            return

        await callback.answer(ADMIN_DISPATCH_UNAVAILABLE, show_alert=True)
    except Exception:
        logger.exception("Administrator operations action failed")
        await callback.answer(ADMIN_DISPATCH_UNAVAILABLE, show_alert=True)


@router.message(AdminStates.awaiting_exception_resolution, AdminFilter())
async def collect_exception_resolution_handler(
    message: Message,
    state: Any,
    operations_repository: OperationsRepository,
) -> None:
    resolution = (message.text or "").strip()
    if not 3 <= len(resolution) <= 1000:
        await message.answer("Enter a resolution between 3 and 1000 characters.")
        return
    if message.from_user is None:
        await state.clear()
        await message.answer(ADMIN_DISPATCH_UNAVAILABLE)
        return
    data = await state.get_data()
    issue_id = data.get("support_issue_id")
    issue_reference = data.get("support_issue_reference", "Support issue")
    if not isinstance(issue_id, str):
        await state.clear()
        await message.answer(ADMIN_DISPATCH_UNAVAILABLE)
        return
    try:
        resolved = await operations_repository.resolve_delivery_support_issue(
            issue_id,
            message.from_user.id,
            resolution,
            idempotency_key=(
                f"telegram:admin:{message.chat.id}:"
                f"{message.from_user.id}:{message.message_id}"
            ),
        )
        await state.clear()
        if not resolved:
            await message.answer(
                "This support issue is no longer open. No delivery or payment state was changed."
            )
            return
        await message.answer(
            ADMIN_OPERATIONS_RESOLUTION_SAVED.format(
                issue_reference=escape(str(issue_reference))
            ),
            parse_mode="HTML",
        )
    except Exception:
        logger.exception("Could not resolve administrator support issue")
        await message.answer(ADMIN_DISPATCH_UNAVAILABLE)
