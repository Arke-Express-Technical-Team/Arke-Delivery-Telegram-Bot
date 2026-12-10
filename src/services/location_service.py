"""Location lookup and classification against the central approved list."""
from data.locations.approved_pickup_locations import APPROVED_PICKUP_LOCATIONS
from models.delivery import Location, LocationCategory


class LocationService:
    def __init__(self, locations: list[Location] | None = None) -> None:
        configured_locations = locations if locations is not None else APPROVED_PICKUP_LOCATIONS
        self._locations = {location.id: location for location in configured_locations}

    async def list_locations(self) -> list[Location]:
        """Return every configured pickup location, including Other."""
        return list(self._locations.values())

    async def get_location(self, location_id: str) -> Location | None:
        """Return a configured pickup location by its stable ID."""
        return self._locations.get(location_id)

    async def list_female_halls(self) -> list[Location]:
        """Return all locations classified as female halls."""
        return [
            location for location in self._locations.values()
            if location.category is LocationCategory.FEMALE_HALL
        ]

    async def list_male_halls(self) -> list[Location]:
        """Return all locations classified as male halls."""
        return [
            location for location in self._locations.values()
            if location.category is LocationCategory.MALE_HALL
        ]

    async def list_other_locations(self) -> list[Location]:
        """Return approved locations that are not classified as halls."""
        return [
            location for location in self._locations.values()
            if location.category is LocationCategory.OTHER
        ]

    async def classify_location(self, location_id: str) -> LocationCategory | None:
        """Return a location's category, or None when its ID is unknown."""
        location = await self.get_location(location_id)
        return location.category if location is not None else None

    async def location_exists(self, location_id: str) -> bool:
        """Check whether a location ID exists in the approved catalogue."""
        return location_id in self._locations
