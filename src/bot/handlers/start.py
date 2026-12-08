"""Minimal /start handler to verify router registration."""
from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

router = Router(name="start")


@router.message(CommandStart())
async def start_handler(message: Message) -> None:
    await message.answer(
        "Welcome to Arke Express delivery. Start a delivery request from the menu."
    )
