"""Authorization filter for Telegram admin-only handlers."""

from aiogram.filters import BaseFilter
from aiogram.types import Message


class AdminFilter(BaseFilter):
    """Match messages sent by Telegram accounts on the configured admin allowlist."""

    async def __call__(
        self,
        message: Message,
        admin_telegram_user_ids: frozenset[int] = frozenset(),
    ) -> bool:
        """Authorize by Telegram's numeric user ID, never by username."""
        user = message.from_user
        return user is not None and user.id in admin_telegram_user_ids
