"""Tests for the editable Telegram message configuration."""

from bot.messages import (
    ADMIN_PAID_REQUEST_NOTIFICATION_MESSAGE,
    DELIVERY_ACCEPTED_MESSAGE_TEMPLATE,
    DROPOFF_BUTTON_LABEL_TEMPLATE,
    DROPOFF_PROMPT,
    PAYMENT_CANCEL_REQUEST_BUTTON_LABEL,
    PAYMENT_CANCELLED_MESSAGE,
    PAYMENT_CHECKOUT_MESSAGE,
    PAYMENT_CONTACT_OWNER_BUTTON_LABEL,
    PAYMENT_EMAIL_PROMPT_MESSAGE,
    PAYMENT_PAY_NOW_BUTTON_LABEL,
    PAYMENT_SUCCESS_MESSAGE,
    PAYMENT_UNAVAILABLE_CONTACT_DRAFT_MESSAGE,
    PAYMENT_UNAVAILABLE_MESSAGE,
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
    message = SAVE_SUCCESS_MESSAGE.format(request_code="ARK-7K3F")

    assert "Reference: ARK-7K3F" in message
    assert "\nReference:" in message
    assert PAYMENT_PAY_NOW_BUTTON_LABEL == "Pay now"
    assert PAYMENT_CANCEL_REQUEST_BUTTON_LABEL == "Cancel request"
    assert "email address" not in message


def test_payment_messages_use_human_readable_request_reference() -> None:
    delivery_details = {
        "request_code": "ARK-7K3F",
        "pickup_name": "Chapel",
        "dropoff_name": "Deborah",
        "delivery_fee": "NGN 700.00",
        "payment_status": "Pending",
    }
    checkout = PAYMENT_CHECKOUT_MESSAGE.format(**delivery_details)
    assert checkout == (
        "Your Paystack checkout is ready.\n\n"
        "Delivery request: ARK-7K3F\n"
        "Pickup location: Chapel\n"
        "Drop-off location: Deborah\n"
        "Delivery fee: NGN 700.00\n"
        "Payment status: Pending\n\n"
        "Tap Pay Securely with Paystack to continue. Choose card or bank transfer "
        "on the secure checkout page. Return to this Telegram chat after payment; "
        "we will confirm it here."
    )
    success = PAYMENT_SUCCESS_MESSAGE.format(request_code="ARK-7K3F")
    email_prompt = PAYMENT_EMAIL_PROMPT_MESSAGE.format(**delivery_details)
    cancelled = PAYMENT_CANCELLED_MESSAGE.format(request_code="ARK-7K3F")

    assert email_prompt == (
        "Send the email address you want to use for your Paystack checkout.\n\n"
        "<b>Delivery request:</b> ARK-7K3F\n"
        "<b>Pickup location:</b> Chapel\n"
        "<b>Drop-off location:</b> Deborah\n"
        "<b>Delivery fee:</b> NGN 700.00\n"
        "<b>Payment status:</b> Pending"
    )

    for message in (checkout, success, email_prompt, cancelled):
        assert "ARK-7K3F" in message
        assert "request-uuid" not in message

    assert cancelled == (
        "Your delivery request ARK-7K3F has been cancelled.\n\n"
        "To start a new delivery request, send /start."
    )

    # The checkout summary is plain text, while the email prompt deliberately
    # bolds each field label and is sent with Telegram's HTML parse mode.
    for line in (
        "Pickup location: Chapel",
        "Drop-off location: Deborah",
        "Delivery fee: NGN 700.00",
        "Payment status: Pending",
    ):
        assert line in checkout

    for line in (
        "<b>Pickup location:</b> Chapel",
        "<b>Drop-off location:</b> Deborah",
        "<b>Delivery fee:</b> NGN 700.00",
        "<b>Payment status:</b> Pending",
    ):
        assert line in email_prompt


def test_payment_unavailable_copy_uses_a_separate_owner_contact_action() -> None:
    message = PAYMENT_UNAVAILABLE_MESSAGE.format(request_code="ARK-7K3F")

    assert "ARK-7K3F" in message
    assert "pending payment" in message
    assert "contact the Arke Express owner" in message
    assert "tr_ea_su_re" not in message
    assert "@" not in message
    assert PAYMENT_CONTACT_OWNER_BUTTON_LABEL == "Contact Arke Express owner"


def test_payment_unavailable_contact_draft_is_well_formatted_and_includes_request_code() -> None:
    message = PAYMENT_UNAVAILABLE_CONTACT_DRAFT_MESSAGE.format(
        request_code="ARK-7K3F"
    )

    assert message == (
        "Hello Arke Express! I need assistance with a payment issue.\n\n"
        "Delivery Request: ARK-7K3F\n\n"
        "I attempted to make a payment for this delivery request, but encountered "
        "an issue with the online checkout and couldn't complete it.\n\n"
        "Please, how do I resolve this so I can proceed with my delivery request?\n\n"
        "Thank you."
    )


def test_admin_paid_request_notification_uses_real_line_breaks() -> None:
    message = format_message(
        ADMIN_PAID_REQUEST_NOTIFICATION_MESSAGE,
        request_code="ARK-JTRJ",
        pickup_name="John",
        dropoff_name="Peter",
        delivery_fee="NGN 800.00",
    )

    assert message == (
        "A delivery request has been paid and is awaiting review.\n\n"
        "Delivery request: ARK-JTRJ\n"
        "Pickup location: John\n"
        "Drop-off location: Peter\n"
        "Delivery fee: NGN 800.00"
    )
    assert "\\n" not in message


def test_delivery_accepted_message_matches_the_customer_notification_copy() -> None:
    message = format_message(
        DELIVERY_ACCEPTED_MESSAGE_TEMPLATE,
        request_code="ARK-N8C8",
    )

    assert message == (
        "<b>Delivery request accepted</b>\n\n"
        "Arke Express has accepted your delivery request <b>ARK-N8C8</b>.\n\n"
        "Your delivery is now being arranged. We will notify you when it is underway."
    )
