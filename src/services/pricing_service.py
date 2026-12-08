"""Configurable price lookup with no Telegram dependencies."""
from models.delivery import Location, PricingResult


class PricingService:
    def __init__(self, prices: dict[tuple[str, str], PricingResult]) -> None:
        self._prices = prices

    async def calculate(self, pickup: Location, dropoff: Location) -> PricingResult | None:
        return self._prices.get((pickup.id, dropoff.id))
