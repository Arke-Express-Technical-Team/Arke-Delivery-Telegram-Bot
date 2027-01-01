"""Tests for numeric Telegram admin authorization."""

from types import SimpleNamespace

import pytest

from bot.filters.admin import AdminFilter


@pytest.mark.asyncio
@pytest.mark.parametrize("user_id", [123456789, 987654321])
async def test_admin_filter_allows_each_configured_admin(user_id: int) -> None:
    message = SimpleNamespace(from_user=SimpleNamespace(id=user_id))
    allowed = await AdminFilter()(
        message,  # type: ignore[arg-type]
        admin_telegram_user_ids=frozenset({123456789, 987654321}),
    )
    assert allowed is True


@pytest.mark.asyncio
async def test_admin_filter_rejects_a_user_id_not_on_the_allowlist() -> None:
    message = SimpleNamespace(from_user=SimpleNamespace(id=111222333))
    allowed = await AdminFilter()(
        message,  # type: ignore[arg-type]
        admin_telegram_user_ids=frozenset({123456789, 987654321}),
    )
    assert allowed is False


@pytest.mark.asyncio
async def test_admin_filter_fails_closed_when_no_admins_are_configured() -> None:
    message = SimpleNamespace(from_user=SimpleNamespace(id=123456789))
    allowed = await AdminFilter()(message)  # type: ignore[arg-type]
    assert allowed is False


@pytest.mark.asyncio
async def test_admin_filter_rejects_updates_without_a_telegram_user() -> None:
    message = SimpleNamespace(from_user=None)
    allowed = await AdminFilter()(
        message,  # type: ignore[arg-type]
        admin_telegram_user_ids=frozenset({123456789}),
    )
    assert allowed is False


@pytest.mark.asyncio
async def test_admin_filter_authorizes_callback_queries_by_numeric_user_id() -> None:
    callback = SimpleNamespace(
        from_user=SimpleNamespace(id=987654321),
        data="admin:accept:request-id",
    )
    allowed = await AdminFilter()(
        callback,  # type: ignore[arg-type]
        admin_telegram_user_ids=frozenset({123456789, 987654321}),
    )
    assert allowed is True


@pytest.mark.asyncio
async def test_admin_filter_rejects_forged_callback_from_non_admin() -> None:
    callback = SimpleNamespace(
        from_user=SimpleNamespace(id=111222333),
        data="admin:accept:request-id",
    )
    allowed = await AdminFilter()(
        callback,  # type: ignore[arg-type]
        admin_telegram_user_ids=frozenset({123456789, 987654321}),
    )
    assert allowed is False



@pytest.mark.asyncio
@pytest.mark.parametrize("user_id", [555666777, 888999000])
async def test_courier_filter_allows_only_configured_numeric_ids(user_id: int) -> None:
    from bot.filters.courier import CourierFilter

    message = SimpleNamespace(from_user=SimpleNamespace(id=user_id))
    allowed = await CourierFilter()(
        message,  # type: ignore[arg-type]
        courier_telegram_user_ids=frozenset({555666777, 888999000}),
    )

    assert allowed is True


@pytest.mark.asyncio
async def test_courier_filter_fails_closed_for_unconfigured_users() -> None:
    from bot.filters.courier import CourierFilter

    message = SimpleNamespace(from_user=SimpleNamespace(id=123456789))
    assert await CourierFilter()(message) is False  # type: ignore[arg-type]
