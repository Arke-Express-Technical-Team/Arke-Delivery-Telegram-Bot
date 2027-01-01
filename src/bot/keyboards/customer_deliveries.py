"""Reusable keyboards for customer delivery lists and details."""

# ruff: noqa: I001 -- keep the shared bot.messages module import with domain types.

from urllib.parse import urlencode

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot import messages
from models.delivery import (
    CustomerDeliveryRequest,
    CustomerDeliveryRequestPage,
    DeliveryRequestStatus,
)


PAGE_SIZE = 5


def build_customer_delivery_list_keyboard(
    page: CustomerDeliveryRequestPage,
    *,
    request_group: str,
    offset: int,
) -> InlineKeyboardMarkup:
    """Build ownership-safe detail links, tabs, and bounded pagination."""
    rows = [
        [
            InlineKeyboardButton(
                text=request.reference_code,
                callback_data=f"deliveries:view:{request.id}:{request_group}:{offset}",
            )
        ]
        for request in page.requests
    ]
    rows.append(
        [
            InlineKeyboardButton(
                text=messages.CUSTOMER_DELIVERY_ACTIVE_TAB_BUTTON_LABEL,
                callback_data="deliveries:list:active:0",
            ),
            InlineKeyboardButton(
                text=messages.CUSTOMER_DELIVERY_HISTORY_TAB_BUTTON_LABEL,
                callback_data="deliveries:list:history:0",
            ),
        ]
    )
    navigation: list[InlineKeyboardButton] = []
    if offset > 0:
        navigation.append(
            InlineKeyboardButton(
                text=messages.CUSTOMER_DELIVERY_PREVIOUS_PAGE_BUTTON_LABEL,
                callback_data=f"deliveries:list:{request_group}:{max(0, offset - PAGE_SIZE)}",
            )
        )
    if offset + len(page.requests) < page.total:
        navigation.append(
            InlineKeyboardButton(
                text=messages.CUSTOMER_DELIVERY_NEXT_PAGE_BUTTON_LABEL,
                callback_data=f"deliveries:list:{request_group}:{offset + PAGE_SIZE}",
            )
        )
    if navigation:
        rows.append(navigation)
    rows.append(
        [
            InlineKeyboardButton(
                text=messages.START_DELIVERY_BUTTON_LABEL,
                callback_data="delivery:start",
            )
        ]
    )
    rows.append([
        InlineKeyboardButton(text=messages.HOME_BUTTON_LABEL, callback_data="navigation:home"),
        InlineKeyboardButton(text=messages.SUPPORT_HELP_BUTTON_LABEL, callback_data="support:help"),
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def build_customer_delivery_confirmation_keyboard(request_id: str) -> InlineKeyboardMarkup:
    """Offer receipt confirmation and problem reporting after courier handoff."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=messages.CUSTOMER_CONFIRM_RECEIPT_BUTTON_LABEL,
                    callback_data=f"deliveries:confirm:{request_id}",
                ),
                InlineKeyboardButton(
                    text=messages.CUSTOMER_REPORT_PROBLEM_BUTTON_LABEL,
                    callback_data=f"deliveries:problem:{request_id}",
                ),
            ]
        ]
    )


def build_customer_delivery_detail_keyboard(
    request: CustomerDeliveryRequest,
    *,
    request_group: str,
    offset: int,
    owner_telegram_username: str,
) -> InlineKeyboardMarkup:
    """Build only customer actions valid for the persisted request state."""
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=messages.CUSTOMER_DELIVERY_BACK_BUTTON_LABEL,
                callback_data=f"deliveries:list:{request_group}:{offset}",
            )
        ],
        [
            InlineKeyboardButton(
                text=messages.HOME_BUTTON_LABEL,
                callback_data="navigation:home",
            ),
            InlineKeyboardButton(
                text=messages.SUPPORT_HELP_BUTTON_LABEL,
                callback_data="support:help",
            ),
        ],
    ]
    if request.status is DeliveryRequestStatus.PENDING_PAYMENT:
        rows.append(
            [
                InlineKeyboardButton(
                    text=messages.CUSTOMER_DELIVERY_RESUME_PAYMENT_BUTTON_LABEL,
                    callback_data=f"payment:resume:{request.id}",
                ),
                InlineKeyboardButton(
                    text=messages.PAYMENT_CANCEL_REQUEST_BUTTON_LABEL,
                    callback_data=f"payment:cancel:{request.id}",
                ),
            ]
        )
    if request.status is DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION:
        rows.append(
            [
                InlineKeyboardButton(
                    text=messages.CUSTOMER_CONFIRM_RECEIPT_BUTTON_LABEL,
                    callback_data=f"deliveries:confirm:{request.id}",
                )
            ]
        )
    if request.status not in {
        DeliveryRequestStatus.COMPLETED,
        DeliveryRequestStatus.CANCELLED,
    }:
        rows.append(
            [
                InlineKeyboardButton(
                    text=messages.CUSTOMER_REPORT_PROBLEM_BUTTON_LABEL,
                    callback_data=f"deliveries:problem:{request.id}",
                )
            ]
        )
    if request.status in {
        DeliveryRequestStatus.COMPLETED,
        DeliveryRequestStatus.CANCELLED,
    }:
        rows.append(
            [
                InlineKeyboardButton(
                    text=messages.CUSTOMER_DELIVERY_REPEAT_BUTTON_LABEL,
                    callback_data=f"deliveries:repeat:{request.id}",
                )
            ]
        )

    username = owner_telegram_username.strip().removeprefix("@")
    support_message = messages.CUSTOMER_DELIVERY_SUPPORT_DRAFT_MESSAGE.format(
        request_code=request.reference_code
    )
    contact_url = f"https://t.me/{username}?{urlencode({'text': support_message})}"
    rows.append(
        [
            InlineKeyboardButton(
                text=messages.CUSTOMER_DELIVERY_CONTACT_BUTTON_LABEL,
                url=contact_url,
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)
