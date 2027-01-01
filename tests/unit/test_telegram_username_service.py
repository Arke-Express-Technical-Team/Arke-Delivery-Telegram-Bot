"""Tests for reusable Telegram username resolution."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from services.telegram_username_service import (
    USERNAME_UNAVAILABLE_LABEL,
    TelegramUsernameResolver,
)


@pytest.mark.asyncio
async def test_resolver_fetches_username_by_id_and_reuses_cached_result():
    bot = SimpleNamespace(
        get_chat=AsyncMock(return_value=SimpleNamespace(username="courier_alpha"))
    )
    resolver = TelegramUsernameResolver(bot)  # type: ignore[arg-type]

    first = await resolver.resolve_display_username(880051)
    second = await resolver.resolve_display_username(880051)

    assert first == "@courier_alpha"
    assert second == "@courier_alpha"
    bot.get_chat.assert_awaited_once_with(chat_id=880051)


@pytest.mark.asyncio
async def test_resolver_never_displays_an_id_when_telegram_has_no_username():
    bot = SimpleNamespace(get_chat=AsyncMock(return_value=SimpleNamespace(username=None)))
    resolver = TelegramUsernameResolver(bot)  # type: ignore[arg-type]

    display_username = await resolver.resolve_display_username(775051)

    assert display_username == USERNAME_UNAVAILABLE_LABEL
    assert "775051" not in display_username
    bot.get_chat.assert_awaited_once_with(chat_id=775051)


@pytest.mark.asyncio
async def test_resolver_maps_multiple_ids_to_display_usernames():
    bot = SimpleNamespace(
        get_chat=AsyncMock(
            side_effect=[
                SimpleNamespace(username="courier_alpha"),
                SimpleNamespace(username="courier_beta"),
            ]
        )
    )
    resolver = TelegramUsernameResolver(bot)  # type: ignore[arg-type]

    usernames = await resolver.resolve_display_usernames({880052, 880051})

    assert usernames == {880051: "@courier_alpha", 880052: "@courier_beta"}
