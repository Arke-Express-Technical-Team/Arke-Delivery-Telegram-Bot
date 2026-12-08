"""Public module interfaces for independent feature implementation."""
from typing import Protocol

from models.delivery import DeliveryRequest, Location, PricingResult


class LocationProvider(Protocol):
    async def list_locations(self) -> list[Location]: ...
    async def get_location(self, location_id: str) -> Location | None: ...


class PricingProvider(Protocol):
    async def calculate(self, pickup: Location, dropoff: Location) -> PricingResult | None: ...


class DeliveryRequestRepository(Protocol):
    async def create(self, request: DeliveryRequest) -> str: ...
