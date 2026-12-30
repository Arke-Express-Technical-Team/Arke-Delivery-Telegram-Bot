"""Load and expose editable user-facing Telegram message copy."""

import json
from pathlib import Path
from typing import Any

_MESSAGES_PATH = Path(__file__).with_name("messages.json")


def _load_messages() -> dict[str, str]:
    """Load message templates from the adjacent JSON configuration file."""
    try:
        raw_messages: Any = json.loads(_MESSAGES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(
            f"Could not load Telegram message configuration: {_MESSAGES_PATH}"
        ) from error

    if not isinstance(raw_messages, dict) or not all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in raw_messages.items()
    ):
        raise RuntimeError(
            "Telegram message configuration must be a JSON object "
            "containing only string keys and string values."
        )

    return raw_messages


_MESSAGES = _load_messages()


def format_message(template: str, **values: object) -> str:
    """Render a configured message template with its dynamic values."""
    return template.format(**values)


WELCOME_MESSAGE = _MESSAGES["welcome_message"]
ADMIN_WELCOME_MESSAGE = _MESSAGES["admin_welcome_message"]
START_DELIVERY_BUTTON_LABEL = _MESSAGES["start_delivery_button_label"]
PICKUP_PROMPT = _MESSAGES["pickup_prompt"]
DROPOFF_PROMPT = _MESSAGES["dropoff_prompt"]
SELECTED_PICKUP_LINE_TEMPLATE = _MESSAGES["selected_pickup_line"]
DROPOFF_BUTTON_LABEL_TEMPLATE = _MESSAGES["dropoff_button_label"]
REVIEW_PROMPT = _MESSAGES["review_prompt"]
REVIEW_SUMMARY_TEMPLATE = _MESSAGES["review_summary"]
CONFIRM_REQUEST_BUTTON_LABEL = _MESSAGES["confirm_request_button_label"]
CHANGE_PICKUP_BUTTON_LABEL = _MESSAGES["change_pickup_button_label"]
CHANGE_DROPOFF_BUTTON_LABEL = _MESSAGES["change_dropoff_button_label"]
PICKUP_LOCATIONS_UNAVAILABLE_MESSAGE = _MESSAGES[
    "pickup_locations_unavailable_message"
]
OTHER_PICKUP_MESSAGE_TEMPLATE = _MESSAGES["other_pickup_message"]
CONTACT_OWNER_BUTTON_LABEL_TEMPLATE = _MESSAGES["contact_owner_button_label"]
OTHER_PICKUP_CONTACT_DRAFT_MESSAGE = _MESSAGES["other_pickup_contact_draft_message"]
INVALID_LOCATION_MESSAGE = _MESSAGES["invalid_location_message"]
UNEXPECTED_ERROR_MESSAGE = _MESSAGES["unexpected_error_message"]
NO_PRICED_DROPOFFS_MESSAGE = _MESSAGES["no_priced_dropoffs_message"]
UNPRICED_ROUTE_MESSAGE = _MESSAGES["unpriced_route_message"]
SAME_LOCATION_MESSAGE = _MESSAGES["same_location_message"]
STALE_SELECTION_MESSAGE = _MESSAGES["stale_selection_message"]
DELIVERY_REQUEST_SAVE_FAILURE_MESSAGE = _MESSAGES[
    "delivery_request_save_failure_message"
]
SAVE_SUCCESS_MESSAGE = _MESSAGES["save_success_message"]
PAYMENT_PAY_NOW_BUTTON_LABEL = _MESSAGES["payment_pay_now_button_label"]
PAYMENT_CANCEL_REQUEST_BUTTON_LABEL = _MESSAGES["payment_cancel_request_button_label"]
PAYMENT_EMAIL_PROMPT_MESSAGE = _MESSAGES["payment_email_prompt_message"]
PAYMENT_CANCELLED_MESSAGE = _MESSAGES["payment_cancelled_message"]
PAYMENT_CANCELLATION_FAILED_MESSAGE = _MESSAGES["payment_cancellation_failed_message"]
INVALID_PAYMENT_EMAIL_MESSAGE = _MESSAGES["invalid_payment_email_message"]
PAYMENT_UNAVAILABLE_MESSAGE = _MESSAGES["payment_unavailable_message"]
PAYMENT_INITIALIZATION_FAILED_MESSAGE = _MESSAGES[
    "payment_initialization_failed_message"
]
PAYMENT_RETRY_BUTTON_LABEL = _MESSAGES["payment_retry_button_label"]
PAYMENT_CONTACT_OWNER_BUTTON_LABEL = _MESSAGES[
    "payment_contact_owner_button_label"
]
PAYMENT_UNAVAILABLE_CONTACT_DRAFT_MESSAGE = _MESSAGES[
    "payment_unavailable_contact_draft_message"
]
PAYMENT_RESUME_BUTTON_LABEL = _MESSAGES["payment_resume_button_label"]
PAYMENT_RETRY_PROMPT_MESSAGE = _MESSAGES["payment_retry_prompt_message"]
PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE = _MESSAGES[
    "payment_request_not_resumable_message"
]
PAYMENT_CHECKOUT_MESSAGE = _MESSAGES["payment_checkout_message"]
PAYMENT_SUCCESS_MESSAGE = _MESSAGES["payment_success_message"]


def format_dropoff_prompt(pickup_name: str) -> str:
    """Render the drop-off prompt with the pickup selected in this conversation."""
    selected_pickup = format_message(
        SELECTED_PICKUP_LINE_TEMPLATE,
        pickup_name=pickup_name,
    )
    return f"{DROPOFF_PROMPT}\n\n{selected_pickup}"
