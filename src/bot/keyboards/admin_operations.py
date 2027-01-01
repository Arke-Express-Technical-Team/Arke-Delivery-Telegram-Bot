"""Keyboard builders for the Phase 3 operations dashboard and exceptions queue."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def _count_value(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


PAGE_SIZE = 5
STATUSES = (
    ("paid", "Paid"),
    ("accepted", "Accepted"),
    ("in_progress", "In progress"),
    ("awaiting_customer_confirmation", "Awaiting confirmation"),
    ("completed", "Completed"),
)


def build_operations_dashboard_keyboard(
    counts: dict[str, object],
    *,
    status: str,
    offset: int,
    total: int,
    request_count: int,
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"{label} · {_count_value(counts.get(key))}",
                callback_data=f"admin:ops:status:{key}:0",
            )
        ]
        for key, label in STATUSES
    ]
    navigation: list[InlineKeyboardButton] = []
    if offset > 0:
        navigation.append(
            InlineKeyboardButton(
                text="Previous",
                callback_data=f"admin:ops:status:{status}:{max(0, offset - PAGE_SIZE)}",
            )
        )
    if offset + request_count < total:
        navigation.append(
            InlineKeyboardButton(
                text="Next",
                callback_data=f"admin:ops:status:{status}:{offset + PAGE_SIZE}",
            )
        )
    if navigation:
        rows.append(navigation)
    rows.append([
        InlineKeyboardButton(
            text="Exceptions",
            callback_data="admin:ops:exceptions:0",
        ),
        InlineKeyboardButton(
            text="Refresh",
            callback_data=f"admin:ops:status:{status}:{offset}",
        ),
    ])
    rows.append([InlineKeyboardButton(text="Home", callback_data="navigation:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_exceptions_keyboard(
    issues: list[dict[str, object]],
    *,
    offset: int,
    total: int,
) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            text=f"{str(issue.get('reference_code', 'Support issue'))} · "
                 f"{str(issue.get('issue_type', '')).replace('_', ' ')}",
            callback_data=f"admin:ops:issue:{issue.get('id')}",
        )]
        for issue in issues
    ]
    navigation: list[InlineKeyboardButton] = []
    if offset > 0:
        navigation.append(InlineKeyboardButton(
            text="Previous",
            callback_data=f"admin:ops:exceptions:{max(0, offset - PAGE_SIZE)}",
        ))
    if offset + len(issues) < total:
        navigation.append(InlineKeyboardButton(
            text="Next",
            callback_data=f"admin:ops:exceptions:{offset + PAGE_SIZE}",
        ))
    if navigation:
        rows.append(navigation)
    rows.append([
        InlineKeyboardButton(text="Dashboard", callback_data="admin:ops:home"),
        InlineKeyboardButton(text="Refresh", callback_data=f"admin:ops:exceptions:{offset}"),
    ])
    rows.append([InlineKeyboardButton(text="Home", callback_data="navigation:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_exception_detail_keyboard(issue_id: str, *, is_open: bool) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if is_open:
        rows.append([
            InlineKeyboardButton(
                text="Record resolution",
                callback_data=f"admin:ops:resolve:{issue_id}",
            )
        ])
    rows.append([
        InlineKeyboardButton(text="Back to exceptions", callback_data="admin:ops:exceptions:0"),
        InlineKeyboardButton(text="Dashboard", callback_data="admin:ops:home"),
    ])
    rows.append([InlineKeyboardButton(text="Home", callback_data="navigation:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_admin_exception_notification_keyboard() -> InlineKeyboardMarkup:
    """Open the authorized administrator's exceptions queue."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(
                text="Open exceptions queue",
                callback_data="admin:ops:exceptions:0",
            )]
        ]
    )
