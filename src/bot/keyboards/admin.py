"""Reusable Telegram keyboards for paid-request administration."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.messages import (
    ADMIN_ACCEPT_REQUEST_BUTTON_LABEL,
    ADMIN_BACK_TO_DASHBOARD_BUTTON_LABEL,
    ADMIN_DISPATCH_ACCEPTED_BUTTON_LABEL,
    ADMIN_DISPATCH_IN_PROGRESS_BUTTON_LABEL,
    ADMIN_NEXT_PAGE_BUTTON_LABEL,
    ADMIN_PREVIOUS_PAGE_BUTTON_LABEL,
    ADMIN_REFRESH_BUTTON_LABEL,
    ADMIN_VIEW_REQUEST_BUTTON_LABEL,
    ADMIN_VIEW_REQUEST_NOTIFICATION_BUTTON_LABEL,
)
from models.delivery import AdminDeliveryRequest


def build_admin_dashboard_keyboard(
    requests: tuple[AdminDeliveryRequest, ...],
    *,
    offset: int,
    total: int,
    page_size: int,
) -> InlineKeyboardMarkup:
    """Build request-detail actions and bounded dashboard pagination."""
    rows = [
        [
            InlineKeyboardButton(
                text=ADMIN_VIEW_REQUEST_BUTTON_LABEL.format(
                    request_code=request.reference_code
                ),
                callback_data=f"admin:view:{request.id}:{offset}",
            )
        ]
        for request in requests
    ]
    navigation: list[InlineKeyboardButton] = []
    if offset > 0:
        navigation.append(
            InlineKeyboardButton(
                text=ADMIN_PREVIOUS_PAGE_BUTTON_LABEL,
                callback_data=f"admin:page:{max(0, offset - page_size)}",
            )
        )
    if offset + len(requests) < total:
        navigation.append(
            InlineKeyboardButton(
                text=ADMIN_NEXT_PAGE_BUTTON_LABEL,
                callback_data=f"admin:page:{offset + page_size}",
            )
        )
    if navigation:
        rows.append(navigation)
    rows.append(
        [
            InlineKeyboardButton(
                text=ADMIN_DISPATCH_ACCEPTED_BUTTON_LABEL,
                callback_data="admin:d:q:a:0",
            ),
            InlineKeyboardButton(
                text=ADMIN_DISPATCH_IN_PROGRESS_BUTTON_LABEL,
                callback_data="admin:d:q:i:0",
            ),
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(
                text=ADMIN_REFRESH_BUTTON_LABEL,
                callback_data=f"admin:page:{offset}",
            )
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(
                text="Operations overview",
                callback_data="admin:ops:home",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_admin_request_keyboard(
    request_id: str,
    *,
    dashboard_offset: int = 0,
) -> InlineKeyboardMarkup:
    """Build the review action and return path to the current dashboard page."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=ADMIN_ACCEPT_REQUEST_BUTTON_LABEL,
                    callback_data=f"admin:accept:{request_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text=ADMIN_BACK_TO_DASHBOARD_BUTTON_LABEL,
                    callback_data=f"admin:page:{dashboard_offset}",
                )
            ],
        ]
    )


def build_admin_back_to_dashboard_keyboard() -> InlineKeyboardMarkup:
    """Build a return action after a request has been accepted."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=ADMIN_BACK_TO_DASHBOARD_BUTTON_LABEL,
                    callback_data="admin:page:0",
                )
            ]
        ]
    )


def build_admin_notification_keyboard(request_id: str) -> InlineKeyboardMarkup:
    """Link a paid-request notification to its review details."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=ADMIN_VIEW_REQUEST_NOTIFICATION_BUTTON_LABEL,
                    callback_data=f"admin:view:{request_id}",
                )
            ]
        ]
    )
