"""Location lookup against an injected approved location set."""
from models.delivery import Location


class LocationService:
    def __init__(self, locations: list[Location]) -> None:
        self._locations = {location.id: location for location in locations}

    async def list_locations(self) -> list[Location]:
        return list(self._locations.values())

    async def get_location(self, location_id: str) -> Location | None:
        return self._locations.get(location_id)
