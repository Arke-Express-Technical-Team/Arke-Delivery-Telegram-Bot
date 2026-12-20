"""Reusable application-boundary validation helpers."""
from models.delivery import Location
from services.contracts import LocationProvider


class InvalidLocationError(ValueError):
    """Raised when an application input does not identify an approved location."""


async def resolve_location(
    location_provider: LocationProvider,
    location_id: str,
) -> Location:
    """Resolve an approved location ID or raise a predictable validation error.

    The provider remains the single source of truth for approved locations.
    Unexpected provider/infrastructure exceptions are deliberately allowed to
    propagate to the application's error boundary.
    """
    if not isinstance(location_id, str) or not location_id.strip():
        raise InvalidLocationError("A valid location ID is required.")

    location = await location_provider.get_location(location_id.strip())
    if location is None:
        raise InvalidLocationError("The selected location is not approved.")

    return location
