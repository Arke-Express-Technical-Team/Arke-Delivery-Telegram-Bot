"""Telegram entry point for starting a delivery request."""

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.messages import START_DELIVERY_BUTTON_LABEL, WELCOME_MESSAGE

router = Router(name="start")


@router.message(CommandStart())
async def start_handler(message: Message) -> None:
    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=START_DELIVERY_BUTTON_LABEL,
                    callback_data="delivery:start",
                )
            ]
        ]
    )
    await message.answer(
        WELCOME_MESSAGE,
        reply_markup=keyboard,
    )
