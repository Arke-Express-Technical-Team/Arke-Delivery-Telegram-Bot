"""Reusable Telegram username lookup for user-facing bot messages."""

import asyncio
import logging
from collections.abc import Collection

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

logger = logging.getLogger(__name__)

USERNAME_UNAVAILABLE_LABEL = "Username unavailable"
_CACHE_MISS = object()


class TelegramUsernameResolver:
    """Resolve Telegram user IDs to display usernames without exposing numeric IDs."""

    def __init__(self, bot: Bot) -> None:
        self._bot = bot
        self._username_cache: dict[int, str | None] = {}
        self._lookup_locks: dict[int, asyncio.Lock] = {}

    async def resolve_display_username(
        self,
        telegram_user_id: int,
        *,
        fallback_username: str | None = None,
    ) -> str:
        """Fetch and format a user's username; never fall back to their numeric ID."""
        if type(telegram_user_id) is not int or telegram_user_id <= 0:
            raise ValueError("A positive Telegram user ID is required.")

        username = await self._lookup_username(telegram_user_id)
        if not username:
            username = fallback_username

        normalized = username.strip().lstrip("@") if username else ""
        return f"@{normalized}" if normalized else USERNAME_UNAVAILABLE_LABEL

    async def resolve_display_usernames(
        self,
        telegram_user_ids: Collection[int],
    ) -> dict[int, str]:
        """Resolve a collection of user IDs for labels such as courier-selection buttons."""
        user_ids = tuple(sorted(set(telegram_user_ids)))
        usernames = await asyncio.gather(
            *(self.resolve_display_username(user_id) for user_id in user_ids)
        )
        return dict(zip(user_ids, usernames, strict=True))

    async def _lookup_username(self, telegram_user_id: int) -> str | None:
        cached_username = self._username_cache.get(telegram_user_id, _CACHE_MISS)
        if cached_username is not _CACHE_MISS:
            return cached_username

        lock = self._lookup_locks.setdefault(telegram_user_id, asyncio.Lock())
        async with lock:
            cached_username = self._username_cache.get(telegram_user_id, _CACHE_MISS)
            if cached_username is not _CACHE_MISS:
                return cached_username

            try:
                chat = await self._bot.get_chat(chat_id=telegram_user_id)
            except TelegramAPIError as error:
                logger.warning(
                    "Could not resolve the username for Telegram user ID %s: %s",
                    telegram_user_id,
                    error,
                )
                return None

            username = chat.username
            self._username_cache[telegram_user_id] = username
            return username
