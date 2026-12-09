"""Location lookup against the centrally maintained approved pickup list."""
from data.locations.approved_pickup_locations import APPROVED_PICKUP_LOCATIONS
from models.delivery import Location


class LocationService:
    def __init__(self, locations: list[Location] | None = None) -> None:
        # Allow injection in tests while using the approved list by default.
        configured_locations = locations if locations is not None else APPROVED_PICKUP_LOCATIONS
        self._locations = {location.id: location for location in configured_locations}

    async def list_locations(self) -> list[Location]:
        """Return the configured pickup options, including the Other option."""
        return list(self._locations.values())

    async def get_location(self, location_id: str) -> Location | None:
        """Return a configured pickup option by its stable ID."""
        return self._locations.get(location_id)
