"""Tests for safe handling of unexpected Telegram update failures."""
import logging
from types import SimpleNamespace

import pytest

from bot.handlers.errors import handle_unexpected_error
from bot.messages import UNEXPECTED_ERROR_MESSAGE


class FakeMessage:
    def __init__(self, *, fail: bool = False) -> None:
        self.responses: list[str] = []
        self.fail = fail

    async def answer(self, message: str) -> None:
        if self.fail:
            raise RuntimeError("telegram transport details")
        self.responses.append(message)


def make_event(message: FakeMessage | None) -> SimpleNamespace:
    update = SimpleNamespace(
        update_id=123,
        message=message,
        edited_message=None,
        callback_query=None,
    )
    return SimpleNamespace(update=update, exception=RuntimeError("internal detail"))


@pytest.mark.asyncio
async def test_unexpected_error_sends_generic_message_and_is_marked_handled(
    caplog: pytest.LogCaptureFixture,
) -> None:
    message = FakeMessage()
    event = make_event(message)

    with caplog.at_level(logging.ERROR):
        try:
            raise RuntimeError("database password must not reach the customer")
        except RuntimeError:
            handled = await handle_unexpected_error(event)

    assert handled is True
    assert message.responses == [UNEXPECTED_ERROR_MESSAGE]
    assert "database password must not reach the customer" in caplog.text
    assert "database password must not reach the customer" not in message.responses[0]


@pytest.mark.asyncio
async def test_error_response_failure_is_logged_without_recursive_handling(
    caplog: pytest.LogCaptureFixture,
) -> None:
    message = FakeMessage(fail=True)
    event = make_event(message)

    with caplog.at_level(logging.ERROR):
        try:
            raise RuntimeError("original update failure")
        except RuntimeError:
            handled = await handle_unexpected_error(event)

    assert handled is True
    assert "Could not send safe error response" in caplog.text
    assert "original update failure" in caplog.text


@pytest.mark.asyncio
async def test_unexpected_error_without_replyable_message_is_handled() -> None:
    event = make_event(None)

    try:
        raise RuntimeError("callback has no message")
    except RuntimeError:
        handled = await handle_unexpected_error(event)

    assert handled is True
