"""Application-level request preparation."""
from models.delivery import (
    DeliveryRequest,
    Location,
    ManualArrangementRequiredError,
)
from services.contracts import PricingProvider


class DeliveryService:
    def __init__(self, pricing: PricingProvider) -> None:
        self._pricing = pricing

    async def prepare_request(self, pickup: Location, dropoff: Location) -> DeliveryRequest | None:
        if pickup.requires_manual_arrangement or dropoff.requires_manual_arrangement:
            raise ManualArrangementRequiredError(
                "This location requires direct arrangement with the owner."
            )

        price = await self._pricing.calculate(pickup, dropoff)
        if price is None:
            return None
        return DeliveryRequest(pickup=pickup, dropoff=dropoff, price=price)

    async def get_priced_dropoffs(
        self,
        pickup: Location,
        locations: list[Location],
    ) -> list[DeliveryRequest]:
        """Return eligible destinations with configured prices for this pickup."""
        available: list[DeliveryRequest] = []
        for location in locations:
            if location.id == pickup.id or location.requires_manual_arrangement:
                continue
            try:
                prepared = await self.prepare_request(pickup, location)
            except ManualArrangementRequiredError:
                continue
            if prepared is not None:
                available.append(prepared)
        return available
