"""Owner-approved pickup options.

Update this file when the owner approves a pickup-location change. Other is a
manual-arrangement option, not a normal location for pricing or delivery requests.
"""
from models.delivery import Location

FEMALE_HALLS = Location(id="female_halls", name="Female Halls")
CHAPEL = Location(id="chapel", name="Chapel")
MALE_HALLS = Location(id="male_halls", name="Male Halls")
CAFE_1_AND_2 = Location(id="cafe_1_and_2", name="Cafe 1 and 2")
CMSS = Location(id="cmss", name="CMSS")
OTHER = Location(
    id="other",
    name="Other",
    requires_manual_arrangement=True,
)

APPROVED_PICKUP_LOCATIONS: tuple[Location, ...] = (
    FEMALE_HALLS,
    CHAPEL,
    MALE_HALLS,
    CAFE_1_AND_2,
    CMSS,
    OTHER,
)
