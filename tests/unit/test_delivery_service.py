from decimal import Decimal

import pytest

from models.delivery import (
    Location,
    ManualArrangementRequiredError,
    PricingResult,
)
from services.delivery_service import DeliveryService


class RecordingPricingProvider:
    def __init__(self) -> None:
        self.called = False

    async def calculate(self, pickup: Location, dropoff: Location) -> PricingResult:
        self.called = True
        return PricingResult(amount=Decimal("1500.00"))


@pytest.mark.asyncio
async def test_manual_arrangement_location_stops_request_before_pricing() -> None:
    pricing = RecordingPricingProvider()
    service = DeliveryService(pricing)

    other = Location(
        id="other",
        name="Other",
        requires_manual_arrangement=True,
    )

    with pytest.raises(ManualArrangementRequiredError):
        await service.prepare_request(other, Location(id="chapel", name="Chapel"))

    assert pricing.called is False


@pytest.mark.asyncio
async def test_normal_locations_can_be_prepared_for_pricing() -> None:
    pricing = RecordingPricingProvider()
    service = DeliveryService(pricing)

    request = await service.prepare_request(
        Location(id="chapel", name="Chapel"),
        Location(id="cmss", name="CMSS"),
    )

    assert request is not None
    assert request.price.amount == Decimal("1500.00")
    assert pricing.called is True
