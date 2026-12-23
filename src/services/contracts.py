"""Public module interfaces for independent feature implementation."""
from typing import Protocol

from models.delivery import (
    DeliveryRequest,
    Location,
    LocationCategory,
    PricingResult,
)


class DeliveryRequestSaveError(Exception):
    """Raised when a delivery request cannot be persisted."""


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
    async def create(self, request: DeliveryRequest) -> str: ...
