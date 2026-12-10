"""Owner-confirmed delivery fees keyed by (pickup_id, dropoff_id).

Keep this business data separate from PricingService. Add a route only after
the owner confirms its fee; an absent route is intentionally unpriced.
"""
from decimal import Decimal

from models.delivery import PricingResult

# IDs correspond to Location.id values. Destination IDs such as "deborah"
# are pricing destination identifiers; this file does not define the drop-off
# selection catalogue.
DELIVERY_PRICES: dict[tuple[str, str], PricingResult] = {
    # Chapel pickup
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
    # Hall-to-hall deliveries
    ("female_halls", "female_halls"): PricingResult(amount=Decimal("700")),
    ("male_halls", "male_halls"): PricingResult(amount=Decimal("800")),
    ("female_halls", "male_halls"): PricingResult(amount=Decimal("850")),
    ("male_halls", "female_halls"): PricingResult(amount=Decimal("850")),
}
