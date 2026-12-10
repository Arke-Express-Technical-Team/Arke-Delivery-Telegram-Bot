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
    # Confirmed hall-category to hall-category fees
    ("female_halls", "female_halls"): PricingResult(amount=Decimal("700")),
    ("male_halls", "male_halls"): PricingResult(amount=Decimal("800")),
    ("female_halls", "male_halls"): PricingResult(amount=Decimal("850")),
    ("male_halls", "female_halls"): PricingResult(amount=Decimal("850")),
}
