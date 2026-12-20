"""Centralized safe handling for unexpected Telegram update failures."""
import logging

from aiogram import Router
from aiogram.types import ErrorEvent, Message

from bot.messages import UNEXPECTED_ERROR_MESSAGE

logger = logging.getLogger(__name__)
router = Router(name="application-errors")


def _message_for_update(event: ErrorEvent) -> Message | None:
    """Return a reply-capable message when the failed update has one."""
    update = event.update
    if update.message is not None:
        return update.message
    if update.edited_message is not None:
        return update.edited_message

    callback_query = update.callback_query
    if callback_query is not None and isinstance(callback_query.message, Message):
        return callback_query.message

    return None


@router.errors()
async def handle_unexpected_error(event: ErrorEvent) -> bool:
    """Log technical details and send a generic response when possible."""
    update_id = event.update.update_id
    logger.exception(
        "Unhandled error while processing Telegram update",
        extra={"update_id": update_id},
    )

    message = _message_for_update(event)
    if message is not None:
        try:
            await message.answer(UNEXPECTED_ERROR_MESSAGE)
        except Exception:
            logger.exception(
                "Could not send safe error response for Telegram update",
                extra={"update_id": update_id},
            )

    # Mark the error as handled so the framework does not emit a second
    # unhandled-error report for the same update.
    return True
