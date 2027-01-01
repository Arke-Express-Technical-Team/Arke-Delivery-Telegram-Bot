"""Keyboard builders for administrator dispatch and courier assignment."""

from collections.abc import Mapping

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.messages import (
    ADMIN_DISPATCH_ASSIGN_BUTTON_LABEL,
    ADMIN_DISPATCH_BACK_BUTTON_LABEL,
    ADMIN_DISPATCH_NEXT_BUTTON_LABEL,
    ADMIN_DISPATCH_PREVIOUS_BUTTON_LABEL,
    ADMIN_DISPATCH_REASSIGN_BUTTON_LABEL,
    ADMIN_REFRESH_BUTTON_LABEL,
)
from models.delivery import AdminDeliveryRequest, AdminDeliveryRequestPage, DeliveryRequestStatus


def build_admin_dispatch_queue_keyboard(
    page: AdminDeliveryRequestPage,
    *,
    request_group: str,
    offset: int,
    page_size: int,
) -> InlineKeyboardMarkup:
    group_code = "a" if request_group == "accepted" else "i"
    rows = [
        [InlineKeyboardButton(
            text=request.reference_code,
            callback_data=f"admin:d:v:{request.id}:{group_code}:{offset}",
        )]
        for request in page.requests
    ]
    navigation: list[InlineKeyboardButton] = []
    if offset > 0:
        navigation.append(InlineKeyboardButton(
            text=ADMIN_DISPATCH_PREVIOUS_BUTTON_LABEL,
            callback_data=f"admin:d:q:{group_code}:{max(0, offset - page_size)}",
        ))
    if offset + len(page.requests) < page.total:
        navigation.append(InlineKeyboardButton(
            text=ADMIN_DISPATCH_NEXT_BUTTON_LABEL,
            callback_data=f"admin:d:q:{group_code}:{offset + page_size}",
        ))
    if navigation:
        rows.append(navigation)
    rows.append([
        InlineKeyboardButton(
            text="Accepted",
            callback_data=f"admin:d:q:a:{offset if request_group == 'accepted' else 0}",
        ),
        InlineKeyboardButton(
            text="In progress",
            callback_data=f"admin:d:q:i:{offset if request_group == 'in_progress' else 0}",
        ),
    ])
    rows.append([
        InlineKeyboardButton(
            text=ADMIN_REFRESH_BUTTON_LABEL,
            callback_data=f"admin:d:q:{group_code}:{offset}",
        )
    ])
    rows.append([InlineKeyboardButton(text="Home", callback_data="navigation:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_admin_dispatch_request_keyboard(
    request: AdminDeliveryRequest,
    *,
    request_group: str,
    offset: int,
    courier_telegram_usernames: Mapping[int, str],
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if request_group == "accepted":
        for courier_id, courier_username in sorted(courier_telegram_usernames.items()):
            rows.append([
                InlineKeyboardButton(
                    text=f"{ADMIN_DISPATCH_ASSIGN_BUTTON_LABEL} · {courier_username}",
                    callback_data=f"admin:d:a:{request.id}:{courier_id}",
                )
            ])
    elif (
        request_group == "in_progress"
        and request.status is DeliveryRequestStatus.IN_PROGRESS
        and request.assigned_courier_telegram_id is not None
    ):
        rows.append([
            InlineKeyboardButton(
                text=ADMIN_DISPATCH_REASSIGN_BUTTON_LABEL,
                callback_data=f"admin:d:r:{request.id}",
            )
        ])
    rows.append([
        InlineKeyboardButton(
            text=ADMIN_DISPATCH_BACK_BUTTON_LABEL,
            callback_data=f"admin:d:q:{'a' if request_group == 'accepted' else 'i'}:{offset}",
        )
    ])
    rows.append([InlineKeyboardButton(text="Home", callback_data="navigation:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_admin_dispatch_reassignment_keyboard(
    courier_telegram_usernames: Mapping[int, str],
) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(
            text=f"Assign · {courier_username}",
            callback_data=f"admin:d:rt:{courier_id}",
        )]
        for courier_id, courier_username in sorted(courier_telegram_usernames.items())
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_admin_dispatch_notification_keyboard(request_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(
                text="View in-progress delivery",
                callback_data=f"admin:d:v:{request_id}:i:0",
            )]
        ]
    )
