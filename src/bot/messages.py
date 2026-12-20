"""Reusable user-facing Telegram messages."""

OTHER_PICKUP_MESSAGE = (
    "This pickup location requires a separate arrangement. "
    "Please contact the Arke Express owner directly via Telegram DM "
    "to arrange it. Your delivery request cannot continue here."
)

INVALID_LOCATION_MESSAGE = (
    "That location isn't on the list. Please choose one of the available locations."
)

UNEXPECTED_ERROR_MESSAGE = (
    "Sorry, something went wrong while processing your request. "
    "Please try again shortly."
)

PICKUP_PROMPT = "Select your pickup location."

DROPOFF_PROMPT = (
    "Select your drop-off location. Only destinations with an approved delivery price are shown."
)

NO_PRICED_DROPOFFS_MESSAGE = (
    "We can't calculate a delivery fee for this pickup location right now. "
    "Please choose another pickup location or contact support."
)

UNPRICED_ROUTE_MESSAGE = (
    "We can't calculate the delivery fee for that route right now. "
    "Please choose another available drop-off location."
)

REVIEW_PROMPT = "Please review your delivery request:"

SAME_LOCATION_MESSAGE = (
    "Pickup and drop-off locations must be different. Please choose another drop-off location."
)

STALE_SELECTION_MESSAGE = (
    "This selection has expired. Please start a new delivery request."
)

DELIVERY_REQUEST_SAVE_FAILURE_MESSAGE = (
    "We couldn't save your delivery request, so it has not been submitted. "
    "Please try again shortly."
)

SAVE_SUCCESS_MESSAGE = (
    "Your delivery request has been recorded.\n"
    "Reference: {request_id}"
)
