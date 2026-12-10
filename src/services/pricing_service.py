"""Look up owner-approved delivery fees without Telegram dependencies."""
from collections.abc import Mapping

from data.pricing.delivery_prices import DELIVERY_PRICES
from models.delivery import Location, PricingResult


class PricingService:
    """Resolve an exact pickup/drop-off pair against configured price data."""

    def __init__(
        self,
        prices: Mapping[tuple[str, str], PricingResult] | None = None,
    ) -> None:
        # Injection keeps the service straightforward to test; production uses
        # the central owner-confirmed data source by default.
        self._prices = prices if prices is not None else DELIVERY_PRICES

    async def calculate(self, pickup: Location, dropoff: Location) -> PricingResult | None:
        """Return the configured fee, or None when the route cannot be priced."""
        if pickup.requires_manual_arrangement or dropoff.requires_manual_arrangement:
            return None

        return self._prices.get((pickup.id, dropoff.id))
