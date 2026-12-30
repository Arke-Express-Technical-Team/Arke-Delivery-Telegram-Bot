"""Owner-confirmed fees keyed by (pickup_id, dropoff_id).

Hall-to-hall keys use the category identifiers female_halls and male_halls.
PricingService maps individual hall locations to these confirmed groups.
Add a route only after the owner confirms its fee.
"""
from decimal import Decimal

from models.delivery import PricingResult

DELIVERY_PRICES: dict[tuple[str, str], PricingResult] = {
    # Chapel pickup to individual named hall destinations
    ("chapel", "deborah"): PricingResult(amount=Decimal("800")),
    ("chapel", "lydia"): PricingResult(amount=Decimal("800")),
    ("chapel", "mary"): PricingResult(amount=Decimal("800")),
    ("chapel", "dorcas"): PricingResult(amount=Decimal("850")),
    ("chapel", "john"): PricingResult(amount=Decimal("900")),
    ("chapel", "peter"): PricingResult(amount=Decimal("900")),
    ("chapel", "joseph"): PricingResult(amount=Decimal("900")),
    ("chapel", "joshua"): PricingResult(amount=Decimal("900")),
    ("chapel", "paul"): PricingResult(amount=Decimal("900")),
    ("chapel", "daniel"): PricingResult(amount=Decimal("950")),
    # Cafe 1 pickup to the owner-confirmed destinations
    ("cafe_1", "chapel"): PricingResult(amount=Decimal("900")),
    ("cafe_1", "deborah"): PricingResult(amount=Decimal("850")),
    ("cafe_1", "lydia"): PricingResult(amount=Decimal("850")),
    ("cafe_1", "dorcas"): PricingResult(amount=Decimal("850")),
    ("cafe_1", "mary"): PricingResult(amount=Decimal("850")),
    ("cafe_1", "joshua"): PricingResult(amount=Decimal("800")),
    ("cafe_1", "peter"): PricingResult(amount=Decimal("800")),
    ("cafe_1", "daniel"): PricingResult(amount=Decimal("800")),
    ("cafe_1", "paul"): PricingResult(amount=Decimal("800")),
    ("cafe_1", "joseph"): PricingResult(amount=Decimal("800")),

    # Cafe 2 pickup to the owner-confirmed destinations
    ("cafe_2", "chapel"): PricingResult(amount=Decimal("900")),
    ("cafe_2", "deborah"): PricingResult(amount=Decimal("900")),
    ("cafe_2", "lydia"): PricingResult(amount=Decimal("900")),
    ("cafe_2", "dorcas"): PricingResult(amount=Decimal("900")),
    ("cafe_2", "mary"): PricingResult(amount=Decimal("900")),
    ("cafe_2", "joshua"): PricingResult(amount=Decimal("900")),
    ("cafe_2", "peter"): PricingResult(amount=Decimal("1000")),
    ("cafe_2", "daniel"): PricingResult(amount=Decimal("1050")),
    ("cafe_2", "paul"): PricingResult(amount=Decimal("1000")),
    ("cafe_2", "joseph"): PricingResult(amount=Decimal("1000")),
    # Confirmed hall-category to hall-category fees
    ("female_halls", "female_halls"): PricingResult(amount=Decimal("700")),
    ("male_halls", "male_halls"): PricingResult(amount=Decimal("800")),
    ("female_halls", "male_halls"): PricingResult(amount=Decimal("850")),
    ("male_halls", "female_halls"): PricingResult(amount=Decimal("850")),
}
