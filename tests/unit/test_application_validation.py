"""Tests for reusable application-boundary location validation."""
from dataclasses import dataclass

import pytest

from data.locations.approved_pickup_locations import CHAPEL
from models.delivery import Location
from services.validation import InvalidLocationError, resolve_location


@dataclass
class FakeLocationProvider:
    location: Location | None
    calls: int = 0

    async def get_location(self, location_id: str) -> Location | None:
        self.calls += 1
        return self.location


@pytest.mark.asyncio
async def test_resolve_location_returns_provider_location() -> None:
    provider = FakeLocationProvider(location=CHAPEL)

    result = await resolve_location(provider, "chapel")

    assert result is CHAPEL
    assert provider.calls == 1


@pytest.mark.parametrize("location_id", [None, "", "   ", 42])
@pytest.mark.asyncio
async def test_resolve_location_rejects_empty_or_non_string_input(
    location_id: object,
) -> None:
    provider = FakeLocationProvider(location=CHAPEL)

    with pytest.raises(InvalidLocationError):
        await resolve_location(provider, location_id)  # type: ignore[arg-type]

    assert provider.calls == 0


@pytest.mark.asyncio
async def test_resolve_location_rejects_unknown_id() -> None:
    provider = FakeLocationProvider(location=None)

    with pytest.raises(InvalidLocationError):
        await resolve_location(provider, "not-approved")

    assert provider.calls == 1


@pytest.mark.asyncio
async def test_provider_failure_is_not_misreported_as_validation_error() -> None:
    class FailingProvider:
        async def get_location(self, location_id: str) -> Location | None:
            raise RuntimeError("provider unavailable")

    with pytest.raises(RuntimeError, match="provider unavailable"):
        await resolve_location(FailingProvider(), "chapel")
