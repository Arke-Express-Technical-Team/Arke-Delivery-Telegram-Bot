"""Framework-independent shared delivery models."""
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


class LocationCategory(StrEnum):
    FEMALE_HALL = "female_hall"
    MALE_HALL = "male_hall"
    OTHER = "other"


class RequestStatus(StrEnum):
    """Persisted lifecycle of a delivery request.

    Payment failure and reversal belong to the separate Payment status model.
    """

    PENDING_PAYMENT = "pending_payment"
    PAID = "paid"
    ACCEPTED = "accepted"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


@dataclass(frozen=True, slots=True)
class Location:
    id: str
    name: str
    category: LocationCategory = LocationCategory.OTHER
    requires_manual_arrangement: bool = False


@dataclass(frozen=True, slots=True)
class PricingResult:
    amount: Decimal
    currency: str = "NGN"


@dataclass(frozen=True, slots=True)
class DeliveryRequest:
    pickup: Location
    dropoff: Location
    price: PricingResult
    customer_telegram_id: int | None = None
    customer_telegram_username: str | None = None
    status: RequestStatus = RequestStatus.PENDING_PAYMENT


class ManualArrangementRequiredError(Exception):
    """Raised when a location requires direct coordination with the owner."""
