"""Authorization filter for Telegram admin-only handlers."""

from aiogram.filters import BaseFilter
from aiogram.types import CallbackQuery, Message


class AdminFilter(BaseFilter):
    """Match Telegram updates from configured admins, using numeric IDs only."""

    async def __call__(
        self,
        event: Message | CallbackQuery,
        admin_telegram_user_ids: frozenset[int] = frozenset(),
    ) -> bool:
        user = event.from_user
        return user is not None and user.id in admin_telegram_user_ids
