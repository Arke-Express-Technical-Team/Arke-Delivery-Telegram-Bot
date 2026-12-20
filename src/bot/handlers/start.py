"""Telegram entry point for starting a delivery request."""

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

router = Router(name="start")


@router.message(CommandStart())
async def start_handler(message: Message) -> None:
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Start delivery request",
                    callback_data="delivery:start",
                )
            ]
        ]
    )
    await message.answer(
        "Welcome to Arke Express. You can start a delivery request below.",
        reply_markup=keyboard,
    )
