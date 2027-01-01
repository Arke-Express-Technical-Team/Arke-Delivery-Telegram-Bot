"""Authorization filter for configured courier-only handlers."""

from aiogram.filters import BaseFilter
from aiogram.types import CallbackQuery, Message


class CourierFilter(BaseFilter):
    """Match Telegram updates from configured couriers, using numeric IDs only."""

    async def __call__(
        self,
        event: Message | CallbackQuery,
        courier_telegram_user_ids: frozenset[int] = frozenset(),
    ) -> bool:
        user = event.from_user
        return user is not None and user.id in courier_telegram_user_ids
