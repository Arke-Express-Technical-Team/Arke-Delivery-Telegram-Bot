"""Framework-independent shared delivery models."""
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


@dataclass(frozen=True, slots=True)
class Location:
    id: str
    name: str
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


class ManualArrangementRequiredError(Exception):
    """Raised when a location requires direct coordination with the owner."""


class RequestStatus(StrEnum):
    DRAFT = "draft"
    CONFIRMED = "confirmed"
