from decimal import Decimal

import pytest

from data.pricing.delivery_prices import DELIVERY_PRICES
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
async def test_default_service_uses_owner_confirmed_pricing_data() -> None:
    service = PricingService()

    assert await service.calculate(
        Location(id="chapel", name="Chapel"),
        Location(id="deborah", name="Deborah"),
    ) == PricingResult(amount=Decimal("800"))


@pytest.mark.asyncio
async def test_all_confirmed_routes_have_the_expected_fees() -> None:
    expected = {
        ("chapel", "deborah"): "800",
        ("chapel", "lydia"): "800",
        ("chapel", "mary"): "800",
        ("chapel", "dorcas"): "850",
        ("chapel", "john"): "900",
        ("chapel", "peter"): "900",
        ("chapel", "joseph"): "900",
        ("chapel", "joshua"): "900",
        ("chapel", "paul"): "900",
        ("chapel", "daniel"): "950",
        ("female_halls", "female_halls"): "700",
        ("male_halls", "male_halls"): "800",
        ("female_halls", "male_halls"): "850",
        ("male_halls", "female_halls"): "850",
    }

    assert {
        route: str(price.amount) for route, price in DELIVERY_PRICES.items()
    } == expected


@pytest.mark.asyncio
async def test_missing_price_returns_none() -> None:
    service = PricingService({})
    assert await service.calculate(Location("a", "A"), Location("b", "B")) is None


@pytest.mark.asyncio
async def test_unconfigured_route_returns_none_in_default_service() -> None:
    service = PricingService()

    assert await service.calculate(
        Location(id="cafe_1_and_2", name="Cafe 1 and 2"),
        Location(id="deborah", name="Deborah"),
    ) is None


@pytest.mark.asyncio
async def test_manual_arrangement_location_is_never_priced() -> None:
    service = PricingService({
        ("other", "deborah"): PricingResult(amount=Decimal("1")),
    })
    other = Location(id="other", name="Other", requires_manual_arrangement=True)

    assert await service.calculate(
        other,
        Location(id="deborah", name="Deborah"),
    ) is None
