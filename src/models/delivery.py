"""Framework-independent shared delivery models."""
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum


@dataclass(frozen=True, slots=True)
class Location:
    id: str
    name: str


@dataclass(frozen=True, slots=True)
class PricingResult:
    amount: Decimal
    currency: str = "NGN"


@dataclass(frozen=True, slots=True)
class DeliveryRequest:
    pickup: Location
    dropoff: Location
    price: PricingResult


class RequestStatus(StrEnum):
    DRAFT = "draft"
    CONFIRMED = "confirmed"
