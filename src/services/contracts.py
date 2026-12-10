"""Public module interfaces for independent feature implementation."""
from typing import Protocol

from models.delivery import DeliveryRequest, Location, PricingResult


class LocationProvider(Protocol):
    async def list_locations(self) -> list[Location]: ...
    async def get_location(self, location_id: str) -> Location | None: ...


class PricingProvider(Protocol):
    """Reusable exact-pair pricing contract shared by application components."""

    async def calculate(self, pickup: Location, dropoff: Location) -> PricingResult | None:
        """Return the configured fee, or None for an unsupported/manual route."""
        ...


class DeliveryRequestRepository(Protocol):
    async def create(self, request: DeliveryRequest) -> str: ...
