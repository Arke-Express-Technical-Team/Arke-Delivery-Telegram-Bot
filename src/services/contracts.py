"""Public module interfaces for independent feature implementation."""
from datetime import datetime
from typing import Any, Protocol

from models.delivery import (
    DeliveryRequest,
    DeliveryRequestStatus,
    Location,
    LocationCategory,
    PaymentAttempt,
    PaymentEvent,
    SavedDeliveryRequest,
    PaymentMethod,
    PaymentStatus,
    PricingResult,
)


class DeliveryRequestRepositoryError(Exception):
    """Base error for delivery request persistence operations."""


class DeliveryRequestSaveError(DeliveryRequestRepositoryError):
    """Raised when a delivery request cannot be persisted."""


class DeliveryRequestRetrievalError(DeliveryRequestRepositoryError):
    """Raised when a delivery request cannot be retrieved."""


class DeliveryRequestStatusUpdateError(DeliveryRequestRepositoryError):
    """Raised when a delivery request status cannot be updated."""


class PaymentRepositoryError(Exception):
    """Base error for payment persistence operations."""


class PaymentCreationError(PaymentRepositoryError):
    """Raised when a payment attempt cannot be created."""


class PaymentRetrievalError(PaymentRepositoryError):
    """Raised when a payment attempt cannot be retrieved."""


class PaymentStatusUpdateError(PaymentRepositoryError):
    """Raised when a payment status cannot be updated."""


class PaymentEventRecordingError(PaymentRepositoryError):
    """Raised when a processed provider event cannot be recorded."""


class PaymentEventAlreadyRecordedError(PaymentEventRecordingError):
    """Raised when a provider event ID was already persisted."""


class LocationProvider(Protocol):
    async def list_locations(self) -> list[Location]: ...
    async def get_location(self, location_id: str) -> Location | None: ...
    async def list_female_halls(self) -> list[Location]: ...
    async def list_male_halls(self) -> list[Location]: ...
    async def list_other_locations(self) -> list[Location]: ...
    async def classify_location(self, location_id: str) -> LocationCategory | None: ...
    async def location_exists(self, location_id: str) -> bool: ...


class PricingProvider(Protocol):
    """Reusable location-pair pricing contract shared by application components."""

    async def calculate(self, pickup: Location, dropoff: Location) -> PricingResult | None:
        """Return the configured fee, or None for an unsupported/manual route."""
        ...


class DeliveryRequestRepository(Protocol):
    """Persistence contract used by the bot and future request-management features."""

    async def create(
        self,
        request: DeliveryRequest,
        *,
        idempotency_key: str | None = None,
    ) -> SavedDeliveryRequest:
        """Persist a request and return its internal UUID plus human-readable code."""
        ...

    async def get(self, request_id: str) -> DeliveryRequest | None:
        """Return one request by ID, or None when it does not exist."""
        ...

    async def get_pending_for_customer(
        self,
        request_id: str,
        customer_telegram_id: int,
    ) -> DeliveryRequest | None:
        """Return a pending request only when it belongs to the Telegram customer."""
        ...

    async def cancel_pending_for_customer(
        self,
        request_id: str,
        customer_telegram_id: int,
    ) -> DeliveryRequest | None:
        """Atomically cancel an owned request only while it is pending payment."""
        ...

    async def get_latest_pending_for_customer(
        self,
        customer_telegram_id: int,
    ) -> tuple[str, DeliveryRequest] | None:
        """Return the latest pending request ID and request for one Telegram customer."""
        ...

    async def update_status(
        self,
        request_id: str,
        status: DeliveryRequestStatus,
    ) -> DeliveryRequest | None:
        """Update a request's lifecycle status; return None when no row exists."""
        ...


class PaymentRepository(Protocol):
    """Persistence contract for independent payment attempts and processed events."""

    async def create(self, attempt: PaymentAttempt) -> str:
        """Persist an attempt and return its database identifier."""
        ...

    async def get_by_reference(self, provider_reference: str) -> PaymentAttempt | None:
        """Retrieve an attempt by its unique provider reference."""
        ...

    async def update_status(
        self,
        provider_reference: str,
        status: PaymentStatus,
        *,
        payment_method: PaymentMethod | None = None,
        provider_transaction_id: str | None = None,
        provider_metadata: dict[str, Any] | None = None,
        checkout_url: str | None = None,
        paid_at: datetime | None = None,
    ) -> PaymentAttempt | None:
        """Update one attempt; return None when its reference does not exist."""
        ...

    async def record_processed_event(self, event: PaymentEvent) -> str:
        """Persist a processed provider event and return its database identifier."""
        ...
