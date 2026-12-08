from decimal import Decimal

import pytest

from models.delivery import Location, PricingResult
from services.pricing_service import PricingService


@pytest.mark.asyncio
async def test_returns_configured_price_for_location_pair() -> None:
    pickup = Location(id="a", name="Pickup A")
    dropoff = Location(id="b", name="Drop-off B")
    expected = PricingResult(amount=Decimal("1500.00"))
    service = PricingService({("a", "b"): expected})
    assert await service.calculate(pickup, dropoff) == expected


@pytest.mark.asyncio
async def test_missing_price_returns_none() -> None:
    service = PricingService({})
    assert await service.calculate(Location("a", "A"), Location("b", "B")) is None
