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
ADMIN_DASHBOARD_MESSAGE_TEMPLATE = _MESSAGES["admin_dashboard_message"]
ADMIN_EMPTY_DASHBOARD_MESSAGE = _MESSAGES["admin_empty_dashboard_message"]
ADMIN_REQUEST_CARD_TEMPLATE = _MESSAGES["admin_request_card"]
ADMIN_REQUEST_DETAILS_TEMPLATE = _MESSAGES["admin_request_details"]
ADMIN_DASHBOARD_UNAVAILABLE_MESSAGE = _MESSAGES["admin_dashboard_unavailable_message"]
ADMIN_REQUEST_NOT_REVIEWABLE_MESSAGE = _MESSAGES["admin_request_not_reviewable_message"]
ADMIN_REQUEST_ALREADY_HANDLED_MESSAGE = _MESSAGES[
    "admin_request_already_handled_message"
]
ADMIN_REQUEST_ALREADY_HANDLED_ALERT = _MESSAGES[
    "admin_request_already_handled_alert"
]
ADMIN_ACCESS_DENIED_MESSAGE = _MESSAGES["admin_access_denied_message"]
ADMIN_UNKNOWN_ACTION_MESSAGE = _MESSAGES["admin_unknown_action_message"]
ADMIN_ACCEPTED_MESSAGE_TEMPLATE = _MESSAGES["admin_accepted_message"]
ADMIN_PAID_REQUEST_NOTIFICATION_MESSAGE = _MESSAGES[
    "admin_paid_request_notification_message"
]
ADMIN_CUSTOMER_USERNAME_MISSING_LABEL = _MESSAGES[
    "admin_customer_username_missing_label"
]
ADMIN_PAYMENT_SUCCESS_LABEL = _MESSAGES["admin_payment_success_label"]
ADMIN_ACCEPT_REQUEST_BUTTON_LABEL = _MESSAGES["admin_accept_request_button_label"]
ADMIN_BACK_TO_DASHBOARD_BUTTON_LABEL = _MESSAGES[
    "admin_back_to_dashboard_button_label"
]
ADMIN_NEXT_PAGE_BUTTON_LABEL = _MESSAGES["admin_next_page_button_label"]
ADMIN_PREVIOUS_PAGE_BUTTON_LABEL = _MESSAGES["admin_previous_page_button_label"]
ADMIN_REFRESH_BUTTON_LABEL = _MESSAGES["admin_refresh_button_label"]
ADMIN_VIEW_REQUEST_BUTTON_LABEL = _MESSAGES["admin_view_request_button_label"]
ADMIN_VIEW_REQUEST_NOTIFICATION_BUTTON_LABEL = _MESSAGES[
    "admin_view_request_notification_button_label"
]

START_DELIVERY_BUTTON_LABEL = _MESSAGES["start_delivery_button_label"]
HOME_BUTTON_LABEL = _MESSAGES["home_button_label"]
BACK_TO_PICKUP_BUTTON_LABEL = _MESSAGES["back_to_pickup_button_label"]
CANCEL_DELIVERY_FLOW_BUTTON_LABEL = _MESSAGES["cancel_delivery_flow_button_label"]
DELIVERY_FLOW_CANCELLED_MESSAGE = _MESSAGES["delivery_flow_cancelled_message"]
START_REQUEST_LOOKUP_FAILED_MESSAGE = _MESSAGES["start_request_lookup_failed_message"]
MY_DELIVERIES_BUTTON_LABEL = _MESSAGES["my_deliveries_button_label"]
CUSTOMER_ACTIVE_DELIVERIES_TITLE_TEMPLATE = _MESSAGES[
    "customer_active_deliveries_title"
]
CUSTOMER_DELIVERY_HISTORY_TITLE_TEMPLATE = _MESSAGES[
    "customer_delivery_history_title"
]
CUSTOMER_DELIVERY_EMPTY_ACTIVE_MESSAGE = _MESSAGES[
    "customer_delivery_empty_active_message"
]
CUSTOMER_DELIVERY_EMPTY_HISTORY_MESSAGE = _MESSAGES[
    "customer_delivery_empty_history_message"
]
CUSTOMER_DELIVERY_LIST_UNAVAILABLE_MESSAGE = _MESSAGES[
    "customer_delivery_list_unavailable_message"
]
CUSTOMER_DELIVERY_NOT_FOUND_MESSAGE = _MESSAGES[
    "customer_delivery_not_found_message"
]
CUSTOMER_DELIVERY_CARD_TEMPLATE = _MESSAGES["customer_delivery_card_template"]
CUSTOMER_DELIVERY_DETAILS_TEMPLATE = _MESSAGES["customer_delivery_details_template"]
CUSTOMER_DELIVERY_ACTIVE_TAB_BUTTON_LABEL = _MESSAGES[
    "customer_delivery_active_tab_button_label"
]
CUSTOMER_DELIVERY_HISTORY_TAB_BUTTON_LABEL = _MESSAGES[
    "customer_delivery_history_tab_button_label"
]
CUSTOMER_DELIVERY_PREVIOUS_PAGE_BUTTON_LABEL = _MESSAGES[
    "customer_delivery_previous_page_button_label"
]
CUSTOMER_DELIVERY_NEXT_PAGE_BUTTON_LABEL = _MESSAGES[
    "customer_delivery_next_page_button_label"
]
CUSTOMER_DELIVERY_BACK_BUTTON_LABEL = _MESSAGES["customer_delivery_back_button_label"]
CUSTOMER_DELIVERY_RESUME_PAYMENT_BUTTON_LABEL = _MESSAGES[
    "customer_delivery_resume_payment_button_label"
]
CUSTOMER_DELIVERY_CONTACT_BUTTON_LABEL = _MESSAGES[
    "customer_delivery_contact_button_label"
]
CUSTOMER_DELIVERY_REPEAT_BUTTON_LABEL = _MESSAGES[
    "customer_delivery_repeat_button_label"
]
CUSTOMER_DELIVERY_TIMELINE_NOT_RECORDED_LABEL = _MESSAGES[
    "customer_delivery_timeline_not_recorded_label"
]
CUSTOMER_DELIVERY_SUPPORT_DRAFT_MESSAGE = _MESSAGES[
    "customer_delivery_support_draft_message"
]
CUSTOMER_DELIVERY_REPEAT_UNAVAILABLE_MESSAGE = _MESSAGES[
    "customer_delivery_repeat_unavailable_message"
]
CUSTOMER_DELIVERY_NEXT_STEP_MESSAGES = {
    status: _MESSAGES[f"customer_delivery_next_{status}"]
    for status in (
        "pending_payment",
        "paid",
        "accepted",
        "in_progress",
        "awaiting_confirmation",
        "completed",
        "cancelled",
    )
}
CUSTOMER_DELIVERY_STATUS_LABELS = {
    "pending_payment": _MESSAGES["customer_delivery_status_pending_payment"],
    "paid": _MESSAGES["customer_delivery_status_paid"],
    "accepted": _MESSAGES["customer_delivery_status_accepted"],
    "in_progress": _MESSAGES["customer_delivery_status_in_progress"],
    "awaiting_customer_confirmation": _MESSAGES[
        "customer_delivery_status_awaiting_customer_confirmation"
    ],
    "completed": _MESSAGES["customer_delivery_status_completed"],
    "cancelled": _MESSAGES["customer_delivery_status_cancelled"],
}
CUSTOMER_DELIVERY_PAYMENT_LABELS = {
    "pending": _MESSAGES["customer_delivery_payment_pending"],
    "success": _MESSAGES["customer_delivery_payment_success"],
    "failed": _MESSAGES["customer_delivery_payment_failed"],
    "abandoned": _MESSAGES["customer_delivery_payment_abandoned"],
    "reversed": _MESSAGES["customer_delivery_payment_reversed"],
    "initialization_failed": _MESSAGES[
        "customer_delivery_payment_initialization_failed"
    ],
}
PICKUP_PROMPT = _MESSAGES["pickup_prompt"]
DROPOFF_PROMPT = _MESSAGES["dropoff_prompt"]
SELECTED_PICKUP_LINE_TEMPLATE = _MESSAGES["selected_pickup_line"]
DROPOFF_BUTTON_LABEL_TEMPLATE = _MESSAGES["dropoff_button_label"]
REVIEW_PROMPT = _MESSAGES["review_prompt"]
REVIEW_SUMMARY_TEMPLATE = _MESSAGES["review_summary"]
CONFIRM_REQUEST_BUTTON_LABEL = _MESSAGES["confirm_request_button_label"]
CHANGE_PICKUP_BUTTON_LABEL = _MESSAGES["change_pickup_button_label"]
CHANGE_DROPOFF_BUTTON_LABEL = _MESSAGES["change_dropoff_button_label"]
PICKUP_LOCATIONS_UNAVAILABLE_MESSAGE = _MESSAGES["pickup_locations_unavailable_message"]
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
PAYMENT_INITIALIZATION_FAILED_MESSAGE = _MESSAGES["payment_initialization_failed_message"]
PAYMENT_RETRY_BUTTON_LABEL = _MESSAGES["payment_retry_button_label"]
PAYMENT_CONTACT_OWNER_BUTTON_LABEL = _MESSAGES["payment_contact_owner_button_label"]
PAYMENT_UNAVAILABLE_CONTACT_DRAFT_MESSAGE = _MESSAGES[
    "payment_unavailable_contact_draft_message"
]
PAYMENT_RESUME_BUTTON_LABEL = _MESSAGES["payment_resume_button_label"]
PAYMENT_RETRY_PROMPT_MESSAGE = _MESSAGES["payment_retry_prompt_message"]
PAYMENT_REQUEST_NOT_RESUMABLE_MESSAGE = _MESSAGES["payment_request_not_resumable_message"]
PAYMENT_CHECKOUT_MESSAGE = _MESSAGES["payment_checkout_message"]
PAYMENT_SUCCESS_MESSAGE = _MESSAGES["payment_success_message"]
DELIVERY_ACCEPTED_MESSAGE_TEMPLATE = _MESSAGES["delivery_accepted_message"]

ADMIN_DISPATCH_ACCEPTED_BUTTON_LABEL = _MESSAGES["admin_dispatch_accepted_button_label"]
ADMIN_DISPATCH_IN_PROGRESS_BUTTON_LABEL = _MESSAGES["admin_dispatch_in_progress_button_label"]
ADMIN_DISPATCH_QUEUE_TITLE = _MESSAGES["admin_dispatch_queue_title"]
ADMIN_DISPATCH_QUEUE_EMPTY = _MESSAGES["admin_dispatch_queue_empty"]
ADMIN_DISPATCH_ACTIVE_TITLE = _MESSAGES["admin_dispatch_active_title"]
ADMIN_DISPATCH_ACTIVE_EMPTY = _MESSAGES["admin_dispatch_active_empty"]
ADMIN_DISPATCH_REQUEST_DETAILS = _MESSAGES["admin_dispatch_request_details"]
ADMIN_DISPATCH_REQUEST_CARD = _MESSAGES["admin_dispatch_request_card"]
ADMIN_DISPATCH_ASSIGN_PROMPT = _MESSAGES["admin_dispatch_assign_prompt"]
ADMIN_DISPATCH_NO_COURIERS = _MESSAGES["admin_dispatch_no_couriers"]
ADMIN_DISPATCH_ASSIGNED = _MESSAGES["admin_dispatch_assigned"]
ADMIN_DISPATCH_REASSIGN_PROMPT = _MESSAGES["admin_dispatch_reassign_prompt"]
ADMIN_DISPATCH_REASSIGN_CHOOSE = _MESSAGES["admin_dispatch_reassign_choose"]
ADMIN_DISPATCH_NO_REPLACEMENT = _MESSAGES["admin_dispatch_no_replacement"]
ADMIN_DISPATCH_SAME_COURIER = _MESSAGES["admin_dispatch_same_courier"]
ADMIN_DISPATCH_REASSIGNED = _MESSAGES["admin_dispatch_reassigned"]
ADMIN_DISPATCH_UNAVAILABLE = _MESSAGES["admin_dispatch_unavailable"]
ADMIN_DISPATCH_STALE = _MESSAGES["admin_dispatch_stale"]
ADMIN_DISPATCH_BACK_BUTTON_LABEL = _MESSAGES["admin_dispatch_back_button_label"]
ADMIN_DISPATCH_ASSIGN_BUTTON_LABEL = _MESSAGES["admin_dispatch_assign_button_label"]
ADMIN_DISPATCH_REASSIGN_BUTTON_LABEL = _MESSAGES["admin_dispatch_reassign_button_label"]
ADMIN_DISPATCH_NEXT_BUTTON_LABEL = _MESSAGES["admin_dispatch_next_button_label"]
ADMIN_DISPATCH_PREVIOUS_BUTTON_LABEL = _MESSAGES["admin_dispatch_previous_button_label"]
ADMIN_DISPATCH_CANCEL_BUTTON_LABEL = _MESSAGES["admin_dispatch_cancel_button_label"]
COURIER_WELCOME = _MESSAGES["courier_welcome"]
COURIER_ACTIVE_BUTTON_LABEL = _MESSAGES["courier_active_button_label"]
COURIER_HISTORY_BUTTON_LABEL = _MESSAGES["courier_history_button_label"]
COURIER_ACTIVE_TITLE = _MESSAGES["courier_active_title"]
COURIER_ACTIVE_EMPTY = _MESSAGES["courier_active_empty"]
COURIER_HISTORY_TITLE = _MESSAGES["courier_history_title"]
COURIER_HISTORY_EMPTY = _MESSAGES["courier_history_empty"]
COURIER_REQUEST_CARD = _MESSAGES["courier_request_card"]
COURIER_REQUEST_DETAILS = _MESSAGES["courier_request_details"]
COURIER_REPORT_DELIVERED_BUTTON_LABEL = _MESSAGES["courier_report_delivered_button_label"]
COURIER_UNABLE_BUTTON_LABEL = _MESSAGES["courier_unable_button_label"]
COURIER_BACK_BUTTON_LABEL = _MESSAGES["courier_back_button_label"]
COURIER_REPORTED = _MESSAGES["courier_reported"]
COURIER_REPORTED_CUSTOMER = _MESSAGES["courier_reported_customer"]
COURIER_ASSIGNED_NOTIFICATION = _MESSAGES["courier_assigned_notification"]
COURIER_REASSIGNED_PREVIOUS = _MESSAGES["courier_reassigned_previous"]
CUSTOMER_DELIVERY_DISPATCHED = _MESSAGES["customer_delivery_dispatched"]
DELIVERY_COMPLETED_CUSTOMER = _MESSAGES["delivery_completed_customer"]
DELIVERY_COMPLETED_COURIER = _MESSAGES["delivery_completed_courier"]
DELIVERY_COMPLETED_ADMIN = _MESSAGES["delivery_completed_admin"]
COURIER_UNABLE_ADMIN = _MESSAGES["courier_unable_admin"]
CUSTOMER_DELIVERY_PROBLEM_ADMIN = _MESSAGES["customer_delivery_problem_admin"]
CUSTOMER_CONFIRM_RECEIPT_BUTTON_LABEL = _MESSAGES["customer_confirm_receipt_button_label"]
CUSTOMER_REPORT_PROBLEM_BUTTON_LABEL = _MESSAGES["customer_report_problem_button_label"]
CUSTOMER_DELIVERY_CONFIRMED = _MESSAGES["customer_delivery_confirmed"]
CUSTOMER_DELIVERY_PROBLEM_PROMPT = _MESSAGES["customer_delivery_problem_prompt"]
CUSTOMER_DELIVERY_PROBLEM_RECEIVED = _MESSAGES["customer_delivery_problem_received"]
CUSTOMER_DELIVERY_ACTION_STALE = _MESSAGES["customer_delivery_action_stale"]
COURIER_UNABLE_PROMPT = _MESSAGES["courier_unable_prompt"]
COURIER_UNABLE_RECEIVED = _MESSAGES["courier_unable_received"]
OPERATION_REASON_INVALID = _MESSAGES["operation_reason_invalid"]
COURIER_ACCESS_DENIED = _MESSAGES["courier_access_denied"]
COURIER_ACTION_UNAVAILABLE = _MESSAGES["courier_action_unavailable"]



def format_dropoff_prompt(pickup_name: str) -> str:
    """Render the drop-off prompt with the pickup selected in this conversation."""
    selected_pickup = format_message(
        SELECTED_PICKUP_LINE_TEMPLATE,
        pickup_name=pickup_name,
    )
    return f"{DROPOFF_PROMPT}\n\n{selected_pickup}"


# Phase 3 support, exceptions, operations visibility, and payment recovery.
SUPPORT_HELP_BUTTON_LABEL = _MESSAGES["support_help_button_label"]
SUPPORT_HELP_MESSAGE = _MESSAGES["support_help_message"]
SUPPORT_ISSUE_RESOLVED_CUSTOMER = _MESSAGES["support_issue_resolved_customer"]
CUSTOMER_CONFIRMATION_REMINDER_MESSAGE = _MESSAGES["customer_confirmation_reminder_message"]
CUSTOMER_CONFIRMATION_OVERDUE_ADMIN = _MESSAGES["customer_confirmation_overdue_admin"]
ADMIN_OPERATIONS_DASHBOARD_TITLE = _MESSAGES["admin_operations_dashboard_title"]
ADMIN_OPERATIONS_RECENT_ACTIVITY_TITLE = _MESSAGES["admin_operations_recent_activity_title"]
ADMIN_OPERATIONS_EMPTY_REQUESTS = _MESSAGES["admin_operations_empty_requests"]
ADMIN_OPERATIONS_EXCEPTIONS_TITLE = _MESSAGES["admin_operations_exceptions_title"]
ADMIN_OPERATIONS_EMPTY_EXCEPTIONS = _MESSAGES["admin_operations_empty_exceptions"]
ADMIN_OPERATIONS_ISSUE_DETAILS = _MESSAGES["admin_operations_issue_details"]
ADMIN_OPERATIONS_RESOLUTION_PROMPT = _MESSAGES["admin_operations_resolution_prompt"]
ADMIN_OPERATIONS_RESOLUTION_SAVED = _MESSAGES["admin_operations_resolution_saved"]
PAYMENT_CHECK_STATUS_BUTTON_LABEL = _MESSAGES["payment_check_status_button_label"]
PAYMENT_STATUS_CONFIRMED_MESSAGE = _MESSAGES["payment_status_confirmed_message"]
PAYMENT_STATUS_PENDING_MESSAGE = _MESSAGES["payment_status_pending_message"]
PAYMENT_STATUS_CHECK_FAILED_MESSAGE = _MESSAGES["payment_status_check_failed_message"]
PAYMENT_CONFIRMATION_DELAY_NOTE = _MESSAGES["payment_confirmation_delay_note"]

CUSTOMER_SUPPORT_ISSUE_ADMIN = _MESSAGES["customer_support_issue_admin"]
