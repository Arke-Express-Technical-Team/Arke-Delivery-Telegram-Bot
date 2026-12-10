"""Look up owner-approved delivery fees without Telegram dependencies."""
from collections.abc import Mapping

from data.pricing.delivery_prices import DELIVERY_PRICES

from models.delivery import Location, LocationCategory, PricingResult


_HALL_PRICE_IDS = {
    LocationCategory.FEMALE_HALL: "female_halls",
    LocationCategory.MALE_HALL: "male_halls",
}


class PricingService:
    """Resolve confirmed prices using exact locations or confirmed hall groups."""

    def __init__(
        self,
        prices: Mapping[tuple[str, str], PricingResult] | None = None,
    ) -> None:
        self._prices = prices if prices is not None else DELIVERY_PRICES

    async def calculate(self, pickup: Location, dropoff: Location) -> PricingResult | None:
        """Return a configured fee; never infer prices for unconfigured routes."""
        if pickup.requires_manual_arrangement or dropoff.requires_manual_arrangement:
            return None

        exact_price = self._prices.get((pickup.id, dropoff.id))
        if exact_price is not None:
            return exact_price

        pickup_group = _HALL_PRICE_IDS.get(pickup.category)
        dropoff_group = _HALL_PRICE_IDS.get(dropoff.category)
        if pickup_group is None or dropoff_group is None:
            return None

        return self._prices.get((pickup_group, dropoff_group))
