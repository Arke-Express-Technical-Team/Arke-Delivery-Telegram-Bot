"""Reusable Telegram keyboards for starting and managing delivery requests."""

from urllib.parse import urlencode

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.messages import (
    CHANGE_DROPOFF_BUTTON_LABEL,
    CHANGE_PICKUP_BUTTON_LABEL,
    CONFIRM_REQUEST_BUTTON_LABEL,
    CONTACT_OWNER_BUTTON_LABEL_TEMPLATE,
    DROPOFF_BUTTON_LABEL_TEMPLATE,
    MY_DELIVERIES_BUTTON_LABEL,
    OTHER_PICKUP_CONTACT_DRAFT_MESSAGE,
    PAYMENT_CANCEL_REQUEST_BUTTON_LABEL,
    PAYMENT_CHECK_STATUS_BUTTON_LABEL,
    PAYMENT_CONTACT_OWNER_BUTTON_LABEL,
    PAYMENT_PAY_NOW_BUTTON_LABEL,
    PAYMENT_RESUME_BUTTON_LABEL,
    PAYMENT_RETRY_BUTTON_LABEL,
    PAYMENT_UNAVAILABLE_CONTACT_DRAFT_MESSAGE,
    START_DELIVERY_BUTTON_LABEL,
    SUPPORT_HELP_BUTTON_LABEL,
    format_message,
)
from models.delivery import DeliveryRequest, Location


def build_start_keyboard(
    pending_request_id: str | None = None,
) -> InlineKeyboardMarkup:
    """Build entry-point controls, including recovery for a saved pending request."""
    rows: list[list[InlineKeyboardButton]] = []
    if pending_request_id:
        rows.append(
            [
                InlineKeyboardButton(
                    text=PAYMENT_RESUME_BUTTON_LABEL,
                    callback_data=f"payment:resume:{pending_request_id}",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(
                text=MY_DELIVERIES_BUTTON_LABEL,
                callback_data="deliveries:open",
            )
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(
                text=START_DELIVERY_BUTTON_LABEL,
                callback_data="delivery:start",
            )
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(
                text=SUPPORT_HELP_BUTTON_LABEL,
                callback_data="support:help",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_pickup_keyboard(locations: list[Location]) -> InlineKeyboardMarkup:
    """Build selectable pickup buttons from the provider's current catalogue."""
    return _build_location_keyboard(locations, callback_prefix="pickup")


def build_other_pickup_keyboard(owner_telegram_username: str) -> InlineKeyboardMarkup:
    """Build a link to the owner with a prefilled manual-arrangement message."""
    username = owner_telegram_username.removeprefix("@")
    contact_url = (
        f"https://t.me/{username}?"
        f"{urlencode({'text': OTHER_PICKUP_CONTACT_DRAFT_MESSAGE})}"
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=CONTACT_OWNER_BUTTON_LABEL_TEMPLATE.format(
                        owner_telegram_username=username
                    ),
                    url=contact_url,
                )
            ]
        ]
    )


def build_dropoff_keyboard(requests: list[DeliveryRequest]) -> InlineKeyboardMarkup:
    """Build drop-off buttons showing each destination's prepared delivery price."""
    rows = [
        [
            InlineKeyboardButton(
                text=format_message(
                    DROPOFF_BUTTON_LABEL_TEMPLATE,
                    location_name=request.dropoff.name,
                    currency=request.price.currency,
                    amount=request.price.amount,
                ),
                callback_data=f"dropoff:{request.dropoff.id}",
            )
        ]
        for request in requests
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_review_keyboard() -> InlineKeyboardMarkup:
    """Build confirmation and navigation controls for the request summary."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=CONFIRM_REQUEST_BUTTON_LABEL,
                    callback_data="delivery:confirm",
                )
            ],
            [
                InlineKeyboardButton(
                    text=CHANGE_PICKUP_BUTTON_LABEL,
                    callback_data="delivery:change_pickup",
                ),
                InlineKeyboardButton(
                    text=CHANGE_DROPOFF_BUTTON_LABEL,
                    callback_data="delivery:change_dropoff",
                ),
            ],
        ]
    )


def build_payment_choice_keyboard(delivery_request_id: str) -> InlineKeyboardMarkup:
    """Offer the customer explicit payment or cancellation choices."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=PAYMENT_PAY_NOW_BUTTON_LABEL,
                    callback_data=f"payment:pay:{delivery_request_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text=PAYMENT_CANCEL_REQUEST_BUTTON_LABEL,
                    callback_data=f"payment:cancel:{delivery_request_id}",
                )
            ],
        ]
    )


def build_payment_email_keyboard(delivery_request_id: str) -> InlineKeyboardMarkup:
    """Keep cancellation available while the customer is entering a payment email."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=PAYMENT_CANCEL_REQUEST_BUTTON_LABEL,
                    callback_data=f"payment:cancel:{delivery_request_id}",
                )
            ]
        ]
    )


def build_paystack_checkout_keyboard(
    authorization_url: str,
    delivery_request_id: str,
) -> InlineKeyboardMarkup:
    """Show Paystack checkout and cancellation controls for the same request."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Pay Securely with Paystack",
                    url=authorization_url,
                )
            ],
            [
                InlineKeyboardButton(
                    text=PAYMENT_CHECK_STATUS_BUTTON_LABEL,
                    callback_data=f"payment:check:{delivery_request_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text=PAYMENT_CANCEL_REQUEST_BUTTON_LABEL,
                    callback_data=f"payment:cancel:{delivery_request_id}",
                )
            ],
        ]
    )


def build_retry_payment_keyboard(delivery_request_id: str) -> InlineKeyboardMarkup:
    """Build a button that reloads a saved pending request before retrying."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=PAYMENT_RETRY_BUTTON_LABEL,
                    callback_data=f"payment:retry:{delivery_request_id}",
                )
            ]
        ]
    )


def build_payment_unavailable_keyboard(
    delivery_request_id: str,
    owner_telegram_username: str,
    request_code: str,
) -> InlineKeyboardMarkup:
    """Offer payment retry and a pre-filled support message to the configured owner."""
    username = owner_telegram_username.strip().removeprefix("@")
    contact_message = format_message(
        PAYMENT_UNAVAILABLE_CONTACT_DRAFT_MESSAGE,
        request_code=request_code,
    )
    contact_url = (
        f"https://t.me/{username}?"
        f"{urlencode({'text': contact_message})}"
    )
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=PAYMENT_RETRY_BUTTON_LABEL,
                    callback_data=f"payment:retry:{delivery_request_id}",
                )
            ],
            [
                InlineKeyboardButton(
                    text=PAYMENT_CONTACT_OWNER_BUTTON_LABEL,
                    url=contact_url,
                )
            ],
        ]
    )


def _build_location_keyboard(
    locations: list[Location],
    callback_prefix: str,
) -> InlineKeyboardMarkup:
    """Build a one-button-per-row keyboard for location selections."""
    rows = [
        [
            InlineKeyboardButton(
                text=location.name,
                callback_data=f"{callback_prefix}:{location.id}",
            )
        ]
        for location in locations
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)
