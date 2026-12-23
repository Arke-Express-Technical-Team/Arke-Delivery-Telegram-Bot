"""Telegram entry point for starting a delivery request."""

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from bot.keyboards.delivery import build_start_keyboard
from bot.messages import WELCOME_MESSAGE

router = Router(name="start")


@router.message(CommandStart())
async def start_handler(message: Message) -> None:
    await message.answer(
        WELCOME_MESSAGE,
        reply_markup=build_start_keyboard(),
    )
