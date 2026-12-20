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

DROPOFF_SELECTION_PENDING_MESSAGE = (
    "Drop-off locations have not yet been approved, so the delivery request "
    "cannot continue. Please check back once the available drop-off locations "
    "have been confirmed."
)

STALE_SELECTION_MESSAGE = (
    "This selection has expired. Please start a new delivery request."
)
