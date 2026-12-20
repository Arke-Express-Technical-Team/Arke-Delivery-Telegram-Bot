"""Owner-approved pickup locations and their classifications.

Update this file when the owner approves a location change. Other is a
manual-arrangement option, not a normal location for pricing or delivery.
"""
from models.delivery import Location, LocationCategory

FEMALE_HALLS: tuple[Location, ...] = (
    Location(id="deborah", name="Deborah", category=LocationCategory.FEMALE_HALL),
    Location(id="lydia", name="Lydia", category=LocationCategory.FEMALE_HALL),
    Location(id="dorcas", name="Dorcas", category=LocationCategory.FEMALE_HALL),
    Location(id="mary", name="Mary", category=LocationCategory.FEMALE_HALL),
)

MALE_HALLS: tuple[Location, ...] = (
    Location(id="joshua", name="Joshua", category=LocationCategory.MALE_HALL),
    Location(id="john", name="John", category=LocationCategory.MALE_HALL),
    Location(id="peter", name="Peter", category=LocationCategory.MALE_HALL),
    Location(id="daniel", name="Daniel", category=LocationCategory.MALE_HALL),
    Location(id="paul", name="Paul", category=LocationCategory.MALE_HALL),
    Location(id="joseph", name="Joseph", category=LocationCategory.MALE_HALL),
)

CHAPEL = Location(id="chapel", name="Chapel")
CAFE_1 = Location(id="cafe_1", name="Cafe 1")
CAFE_2 = Location(id="cafe_2", name="Cafe 2")
CMSS = Location(id="cmss", name="CMSS")
OTHER = Location(
    id="other",
    name="Other",
    requires_manual_arrangement=True,
)

OTHER_LOCATIONS: tuple[Location, ...] = (
    CHAPEL,
    CAFE_1,
    CAFE_2,
    CMSS,
    OTHER,
)

APPROVED_PICKUP_LOCATIONS: tuple[Location, ...] = (
    *FEMALE_HALLS,
    *MALE_HALLS,
    *OTHER_LOCATIONS,
)
