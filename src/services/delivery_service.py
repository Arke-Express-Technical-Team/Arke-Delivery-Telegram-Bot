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
