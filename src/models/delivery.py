"""Framework-independent shared delivery models."""
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


class LocationCategory(StrEnum):
    FEMALE_HALL = "female_hall"
    MALE_HALL = "male_hall"
    OTHER = "other"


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


class ManualArrangementRequiredError(Exception):
    """Raised when a location requires direct coordination with the owner."""


class RequestStatus(StrEnum):
    DRAFT = "draft"
    CONFIRMED = "confirmed"
