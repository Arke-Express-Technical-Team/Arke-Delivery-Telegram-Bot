"""Reusable keyboards for the courier work queue and delivery actions."""

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.messages import (
    COURIER_ACTIVE_BUTTON_LABEL,
    COURIER_BACK_BUTTON_LABEL,
    COURIER_HISTORY_BUTTON_LABEL,
    COURIER_REPORT_DELIVERED_BUTTON_LABEL,
    COURIER_UNABLE_BUTTON_LABEL,
)
from models.delivery import (
    CourierDeliveryRequest,
    CourierDeliveryRequestPage,
    DeliveryRequestStatus,
)


def build_courier_start_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=COURIER_ACTIVE_BUTTON_LABEL,
                    callback_data="courier:queue:active:0",
                )
            ],
            [
                InlineKeyboardButton(
                    text=COURIER_HISTORY_BUTTON_LABEL,
                    callback_data="courier:queue:history:0",
                )
            ],
        ]
    )


def build_courier_queue_keyboard(
    page: CourierDeliveryRequestPage,
    *,
    request_group: str,
    offset: int,
    page_size: int,
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=request.reference_code,
                callback_data=f"courier:view:{request.id}:{request_group}:{offset}",
            )
        ]
        for request in page.requests
    ]
    if offset > 0:
        rows.append([
            InlineKeyboardButton(
                text="Previous",
                callback_data=f"courier:queue:{request_group}:{max(0, offset - page_size)}",
            )
        ])
    if offset + len(page.requests) < page.total:
        rows.append([
            InlineKeyboardButton(
                text="Next",
                callback_data=f"courier:queue:{request_group}:{offset + page_size}",
            )
        ])
    rows.append([
        InlineKeyboardButton(
            text=COURIER_BACK_BUTTON_LABEL,
            callback_data="courier:home",
        )
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_courier_detail_keyboard(
    request: CourierDeliveryRequest,
    *,
    request_group: str,
    offset: int,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if request.status is DeliveryRequestStatus.IN_PROGRESS:
        rows.extend([
            [InlineKeyboardButton(
                text=COURIER_REPORT_DELIVERED_BUTTON_LABEL,
                callback_data=f"courier:report:{request.id}",
            )],
            [InlineKeyboardButton(
                text=COURIER_UNABLE_BUTTON_LABEL,
                callback_data=f"courier:unable:{request.id}",
            )],
        ])
    rows.append([
        InlineKeyboardButton(
            text=COURIER_BACK_BUTTON_LABEL,
            callback_data=f"courier:queue:{request_group}:{offset}",
        )
    ])
    rows.append([InlineKeyboardButton(text="Home", callback_data="courier:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_courier_notification_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(
                text=COURIER_ACTIVE_BUTTON_LABEL,
                callback_data="courier:queue:active:0",
            )]
        ]
    )
