"""Keyboard builders for customer help and support."""

from urllib.parse import urlencode

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup


def build_help_keyboard(owner_telegram_username: str) -> InlineKeyboardMarkup:
    username = owner_telegram_username.strip().removeprefix("@")
    support_message = "Hello Arke Express. I need help with a delivery request."
    contact_url = f"https://t.me/{username}?{urlencode({'text': support_message})}"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Contact Arke Express support", url=contact_url)],
            [InlineKeyboardButton(text="My deliveries", callback_data="deliveries:open")],
            [InlineKeyboardButton(text="Start a delivery", callback_data="delivery:start")],
            [InlineKeyboardButton(text="Home", callback_data="navigation:home")],
        ]
    )
