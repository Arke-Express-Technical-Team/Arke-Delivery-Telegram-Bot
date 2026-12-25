"""Tests for the editable Telegram message configuration."""

from bot.messages import (
    DROPOFF_BUTTON_LABEL_TEMPLATE,
    DROPOFF_PROMPT,
    PAYMENT_CANCEL_REQUEST_BUTTON_LABEL,
    PAYMENT_PAY_NOW_BUTTON_LABEL,
    REVIEW_PROMPT,
    REVIEW_SUMMARY_TEMPLATE,
    SAVE_SUCCESS_MESSAGE,
    SELECTED_PICKUP_LINE_TEMPLATE,
    format_message,
)


def test_dropoff_copy_includes_the_selected_pickup() -> None:
    selected_pickup = format_message(
        SELECTED_PICKUP_LINE_TEMPLATE,
        pickup_name="Chapel",
    )

    prompt = f"{DROPOFF_PROMPT}\n\n{selected_pickup}"

    assert "Chapel" in prompt
    assert "delivery fee is shown" in prompt


def test_dropoff_button_copy_formats_destination_and_price() -> None:
    label = format_message(
        DROPOFF_BUTTON_LABEL_TEMPLATE,
        location_name="Deborah",
        currency="NGN",
        amount=800,
    )

    assert label == "Deborah — NGN 800.00"


def test_review_copy_formats_request_details() -> None:
    summary = format_message(
        REVIEW_SUMMARY_TEMPLATE,
        review_prompt=REVIEW_PROMPT,
        pickup_name="Chapel",
        dropoff_name="Deborah",
        currency="NGN",
        amount=800,
    )

    assert "Pickup: Chapel" in summary
    assert "Drop-off: Deborah" in summary
    assert "Delivery fee: NGN 800.00" in summary


def test_success_copy_offers_payment_or_cancellation_before_email_collection() -> None:
    message = SAVE_SUCCESS_MESSAGE.format(request_id="request-123")

    assert "Reference: request-123" in message
    assert "\nReference:" in message
    assert PAYMENT_PAY_NOW_BUTTON_LABEL == "Pay now"
    assert PAYMENT_CANCEL_REQUEST_BUTTON_LABEL == "Cancel request"
    assert "email address" not in message
