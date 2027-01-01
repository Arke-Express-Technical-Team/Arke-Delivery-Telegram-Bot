"""Framework-independent shared delivery and payment models."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any


class LocationCategory(StrEnum):
    FEMALE_HALL = "female_hall"
    MALE_HALL = "male_hall"
    OTHER = "other"


class DeliveryRequestStatus(StrEnum):
    """Persisted lifecycle of a delivery request, independent of payment outcomes."""

    PENDING_PAYMENT = "pending_payment"
    PAID = "paid"
    ACCEPTED = "accepted"
    IN_PROGRESS = "in_progress"
    AWAITING_CUSTOMER_CONFIRMATION = "awaiting_customer_confirmation"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


RequestStatus = DeliveryRequestStatus


ALLOWED_DELIVERY_STATUS_TRANSITIONS: dict[
    DeliveryRequestStatus, frozenset[DeliveryRequestStatus]
] = {
    DeliveryRequestStatus.PENDING_PAYMENT: frozenset(
        {DeliveryRequestStatus.PAID, DeliveryRequestStatus.CANCELLED}
    ),
    DeliveryRequestStatus.PAID: frozenset({DeliveryRequestStatus.ACCEPTED}),
    DeliveryRequestStatus.ACCEPTED: frozenset({DeliveryRequestStatus.IN_PROGRESS}),
    DeliveryRequestStatus.IN_PROGRESS: frozenset(
        {DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION}
    ),
    DeliveryRequestStatus.AWAITING_CUSTOMER_CONFIRMATION: frozenset(
        {DeliveryRequestStatus.COMPLETED}
    ),
    DeliveryRequestStatus.COMPLETED: frozenset(),
    DeliveryRequestStatus.CANCELLED: frozenset(),
}


class PaymentStatus(StrEnum):
    """Lifecycle of one payment attempt; it never represents delivery progress."""

    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"
    ABANDONED = "abandoned"
    REVERSED = "reversed"
    INITIALIZATION_FAILED = "initialization_failed"


class PaymentMethod(StrEnum):
    CARD = "card"
    BANK_TRANSFER = "bank_transfer"


class PaymentEventProcessingStatus(StrEnum):
    RECEIVED = "received"
    PROCESSING = "processing"
    PROCESSED = "processed"
    FAILED = "failed"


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
    status: DeliveryRequestStatus = DeliveryRequestStatus.PENDING_PAYMENT
    reference_code: str | None = None
    created_at: datetime | None = None
    paid_at: datetime | None = None
    accepted_at: datetime | None = None
    in_progress_at: datetime | None = None
    assigned_courier_telegram_id: int | None = None
    assigned_at: datetime | None = None
    delivery_reported_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class CustomerDeliveryRequest:
    """Customer-safe view of one persisted delivery and its lifecycle timeline."""

    id: str
    reference_code: str
    pickup: Location
    dropoff: Location
    price: PricingResult
    status: DeliveryRequestStatus
    payment_status: PaymentStatus
    created_at: datetime
    paid_at: datetime | None = None
    accepted_at: datetime | None = None
    in_progress_at: datetime | None = None
    assigned_at: datetime | None = None
    delivery_reported_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class CustomerDeliveryRequestPage:
    """One bounded page of a customer's active deliveries or delivery history."""

    requests: tuple[CustomerDeliveryRequest, ...]
    total: int
    completed_count: int = 0
    cancelled_count: int = 0


@dataclass(frozen=True, slots=True)
class AdminDeliveryRequest:
    """Persisted request details exposed only to authorized operations handlers."""

    id: str
    reference_code: str
    customer_telegram_id: int
    customer_telegram_username: str | None
    pickup: Location
    dropoff: Location
    price: PricingResult
    status: DeliveryRequestStatus
    payment_status: PaymentStatus
    created_at: datetime
    accepted_at: datetime | None = None
    assigned_courier_telegram_id: int | None = None
    assigned_at: datetime | None = None
    in_progress_at: datetime | None = None
    delivery_reported_at: datetime | None = None
    completed_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class AdminDeliveryRequestPage:
    """One bounded page of administrator-visible dispatch requests."""

    requests: tuple[AdminDeliveryRequest, ...]
    total: int


@dataclass(frozen=True, slots=True)
class CourierDeliveryRequest:
    """Courier-safe projection; it deliberately excludes customer identity fields."""

    id: str
    reference_code: str
    pickup: Location
    dropoff: Location
    price: PricingResult
    status: DeliveryRequestStatus
    created_at: datetime
    assigned_at: datetime | None = None
    in_progress_at: datetime | None = None
    delivery_reported_at: datetime | None = None
    completed_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class CourierDeliveryRequestPage:
    """One bounded page of one courier's assigned work or completed history."""

    requests: tuple[CourierDeliveryRequest, ...]
    total: int


@dataclass(frozen=True, slots=True)
class PaidDeliveryRequestPage:
    """One bounded page and the total number of paid requests awaiting review."""

    requests: tuple[AdminDeliveryRequest, ...]
    total: int


@dataclass(frozen=True, slots=True)
class SavedDeliveryRequest:
    id: str
    reference_code: str


@dataclass(frozen=True, slots=True)
class PaymentAttempt:
    delivery_request_id: str
    provider_reference: str
    amount: Decimal
    payment_method: PaymentMethod | None = None
    currency: str = "NGN"
    status: PaymentStatus = PaymentStatus.PENDING
    provider_transaction_id: str | None = None
    checkout_url: str | None = None
    provider_metadata: dict[str, Any] = field(default_factory=dict)
    id: str | None = None
    paid_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    customer_email: str | None = None


@dataclass(frozen=True, slots=True)
class PaymentEvent:
    event_type: str
    payload: dict[str, Any]
    provider_event_id: str | None = None
    payment_reference: str | None = None
    payment_id: str | None = None
    id: str | None = None
    processing_status: PaymentEventProcessingStatus = PaymentEventProcessingStatus.RECEIVED
    received_at: datetime | None = None
    processed_at: datetime | None = None


class ManualArrangementRequiredError(Exception):
    """Raised when a location requires direct coordination with the owner."""
