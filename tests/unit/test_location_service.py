from models.delivery import Location
from services.location_service import LocationService


async def test_default_location_service_returns_owner_approved_pickup_options() -> None:
    service = LocationService()

    locations = await service.list_locations()

    assert [location.name for location in locations] == [
        "Female Halls",
        "Chapel",
        "Male Halls",
        "Cafe 1 and 2",
        "CMSS",
        "Other",
    ]


async def test_other_is_marked_for_manual_arrangement() -> None:
    service = LocationService()

    other = await service.get_location("other")

    assert other is not None
    assert other.requires_manual_arrangement is True


async def test_unknown_location_id_returns_none() -> None:
    service = LocationService()

    assert await service.get_location("not-approved") is None


async def test_location_service_supports_injected_locations() -> None:
    custom_location = Location(id="test", name="Test Location")
    service = LocationService(locations=[custom_location])

    assert await service.list_locations() == [custom_location]
