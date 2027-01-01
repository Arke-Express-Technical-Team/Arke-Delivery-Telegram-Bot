"""Public module interfaces for independent feature implementation."""

from datetime import datetime
from typing import Any, Protocol

from models.delivery import (
    AdminDeliveryRequest,
    AdminDeliveryRequestPage,
    CourierDeliveryRequest,
    CourierDeliveryRequestPage,
    CustomerDeliveryRequest,
    CustomerDeliveryRequestPage,
    DeliveryRequest,
    DeliveryRequestStatus,
    Location,
    LocationCategory,
    PaidDeliveryRequestPage,
    PaymentAttempt,
    PaymentEvent,
    PaymentMethod,
    PaymentStatus,
    PricingResult,
    SavedDeliveryRequest,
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
    """Persistence contract used by the bot and request-management features."""

    async def create(
        self,
        request: DeliveryRequest,
        *,
        idempotency_key: str | None = None,
    ) -> SavedDeliveryRequest: ...
    async def get(self, request_id: str) -> DeliveryRequest | None: ...
    async def get_pending_for_customer(
        self, request_id: str, customer_telegram_id: int
    ) -> DeliveryRequest | None: ...
    async def cancel_pending_for_customer(
        self, request_id: str, customer_telegram_id: int
    ) -> DeliveryRequest | None: ...
    async def get_latest_pending_for_customer(
        self, customer_telegram_id: int
    ) -> tuple[str, DeliveryRequest] | None: ...
    async def list_paid_for_review(
        self, *, limit: int, offset: int
    ) -> PaidDeliveryRequestPage:
        """Return only paid requests that have a successful payment attempt."""
        ...
    async def get_paid_for_review(self, request_id: str) -> AdminDeliveryRequest | None:
        """Retrieve one request only while it remains eligible for review."""
        ...
    async def accept_paid_request(
        self, request_id: str, admin_telegram_user_id: int
    ) -> AdminDeliveryRequest | None:
        """Atomically accept a paid request.

        A retry from the same winning admin returns the existing acceptance;
        a different admin receives None and cannot replace the original actor.
        """
        ...

    async def list_admin_dispatch_requests(
        self, request_group: str, *, limit: int, offset: int
    ) -> AdminDeliveryRequestPage: ...
    async def get_admin_dispatch_request(
        self, request_id: str, request_group: str
    ) -> AdminDeliveryRequest | None: ...
    async def assign_courier(
        self,
        request_id: str,
        admin_telegram_user_id: int,
        courier_telegram_user_id: int,
        *,
        idempotency_key: str,
    ) -> AdminDeliveryRequest | None: ...
    async def reassign_courier(
        self,
        request_id: str,
        admin_telegram_user_id: int,
        expected_courier_telegram_user_id: int,
        new_courier_telegram_user_id: int,
        reason: str,
        *,
        idempotency_key: str,
    ) -> AdminDeliveryRequest | None: ...
    async def list_active_for_courier(
        self, courier_telegram_id: int, *, limit: int, offset: int
    ) -> CourierDeliveryRequestPage: ...
    async def list_history_for_courier(
        self, courier_telegram_id: int, *, limit: int, offset: int
    ) -> CourierDeliveryRequestPage: ...
    async def get_for_courier(
        self, request_id: str, courier_telegram_id: int
    ) -> CourierDeliveryRequest | None: ...
    async def report_delivery(
        self, request_id: str, courier_telegram_id: int, *, idempotency_key: str
    ) -> CourierDeliveryRequest | None: ...
    async def confirm_delivery(
        self,
        request_id: str,
        customer_telegram_id: int,
        admin_telegram_user_ids: tuple[int, ...],
        *,
        idempotency_key: str,
    ) -> CustomerDeliveryRequest | None: ...
    async def report_courier_unable_to_deliver(
        self,
        request_id: str,
        courier_telegram_id: int,
        reason: str,
        admin_telegram_user_ids: tuple[int, ...],
        *,
        idempotency_key: str,
    ) -> bool: ...
    async def report_customer_delivery_problem(
        self,
        request_id: str,
        customer_telegram_id: int,
        reason: str,
        admin_telegram_user_ids: tuple[int, ...],
        *,
        idempotency_key: str,
    ) -> bool: ...
    async def list_active_for_customer(
        self, customer_telegram_id: int, *, limit: int, offset: int
    ) -> CustomerDeliveryRequestPage: ...
    async def list_history_for_customer(
        self, customer_telegram_id: int, *, limit: int, offset: int
    ) -> CustomerDeliveryRequestPage: ...
    async def get_for_customer(
        self, request_id: str, customer_telegram_id: int
    ) -> CustomerDeliveryRequest | None: ...
    async def transition_status(
        self,
        request_id: str,
        expected_status: DeliveryRequestStatus,
        target_status: DeliveryRequestStatus,
    ) -> DeliveryRequest | None:
        """Apply one allowed lifecycle transition only when the expected state matches."""
        ...
    async def update_status(
        self, request_id: str, status: DeliveryRequestStatus
    ) -> DeliveryRequest | None: ...


class PaymentRepository(Protocol):
    """Persistence contract for independent payment attempts and processed events."""

    async def create(self, attempt: PaymentAttempt) -> str: ...
    async def get_by_reference(self, provider_reference: str) -> PaymentAttempt | None: ...
    async def mark_pending_terminal(
        self, provider_reference: str, status: PaymentStatus
    ) -> PaymentAttempt | None:
        """Atomically close a pending attempt only if it is still pending."""
        ...
    async def list_pending_for_delivery(self, delivery_request_id: str) -> list[PaymentAttempt]: ...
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
    ) -> PaymentAttempt | None: ...
    async def record_processed_event(self, event: PaymentEvent) -> str: ...
