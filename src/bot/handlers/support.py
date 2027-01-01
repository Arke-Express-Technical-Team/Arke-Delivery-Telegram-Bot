"""Customer help entry point; delivery reports remain tied to owned requests."""

from aiogram import F, Router
from aiogram.types import CallbackQuery, Message

from bot.keyboards.support import build_help_keyboard
from bot.messages import SUPPORT_HELP_MESSAGE

router = Router(name="support")


@router.callback_query(F.data == "support:help")
async def customer_help_handler(
    callback: CallbackQuery,
    owner_telegram_username: str,
) -> None:
    if isinstance(callback.message, Message):
        await callback.message.answer(
            SUPPORT_HELP_MESSAGE,
            reply_markup=build_help_keyboard(owner_telegram_username),
            parse_mode="HTML",
        )
    await callback.answer()
