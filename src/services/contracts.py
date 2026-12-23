"""Public module interfaces for independent feature implementation."""
from typing import Protocol

from models.delivery import (
    DeliveryRequest,
    Location,
    LocationCategory,
    PricingResult,
    RequestStatus,
)


class DeliveryRequestRepositoryError(Exception):
    """Base error for delivery request persistence operations."""


class DeliveryRequestSaveError(DeliveryRequestRepositoryError):
    """Raised when a delivery request cannot be persisted."""


class DeliveryRequestRetrievalError(DeliveryRequestRepositoryError):
    """Raised when a delivery request cannot be retrieved."""


class DeliveryRequestStatusUpdateError(DeliveryRequestRepositoryError):
    """Raised when a delivery request status cannot be updated."""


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

    async def create(self, request: DeliveryRequest) -> str:
        """Persist a confirmed request and return its database identifier."""
        ...

    async def get(self, request_id: str) -> DeliveryRequest | None:
        """Return one request by ID, or None when it does not exist."""
        ...

    async def update_status(
        self,
        request_id: str,
        status: RequestStatus,
    ) -> DeliveryRequest | None:
        """Update a request's lifecycle status; return None when no row exists."""
        ...
