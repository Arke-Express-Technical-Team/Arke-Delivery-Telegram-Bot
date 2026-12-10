# Shared contracts and module boundaries

These interfaces are the integration baseline. Discuss changes before dependent modules implement against them.

## Domain models

In src/models/delivery.py:
- Location(id: str, name: str, requires_manual_arrangement: bool = False): stable ID plus display name. Set the flag to True for options that require owner coordination rather than normal delivery processing.
- PricingResult(amount: Decimal, currency: str = "NGN"): money uses Decimal, not float.
- DeliveryRequest(pickup, dropoff, price): prepared request payload.
- ManualArrangementRequiredError: raised when a selected location cannot proceed through normal request preparation.
- RequestStatus: initial vocabulary; persistence and transitions are not implemented.

## Approved pickup data

In src/data/locations/approved_pickup_locations.py:
- APPROVED_PICKUP_LOCATIONS is the single source of truth for the owner's approved pickup options.
- The list currently contains Female Halls, Chapel, Male Halls, Cafe 1 and 2, CMSS, and Other.
- Other is a special option with requires_manual_arrangement=True. It is a conversation handoff, not a location to price or submit.
- LocationService() loads this data by default. Tests may inject an explicit list.

## Pricing data

In src/data/pricing/delivery_prices.py:
- DELIVERY_PRICES is the single source of truth for the confirmed delivery fees.
- Each key is a tuple of stable IDs: (pickup_id, dropoff_id). Each value is a PricingResult with a Decimal amount and NGN currency.
- The current entries are Chapel -> Deborah (800), Lydia (800), Mary (800), Dorcas (850), John (900), Peter (900), Joseph (900), Joshua (900), Paul (900), Daniel (950); Female Halls -> Female Halls (700) and Male Halls (850); Male Halls -> Male Halls (800) and Female Halls (850).
- Destination identifiers in this table are pricing identifiers, not a declaration of the approved drop-off selection catalogue.
- Only listed pairs are priced. Do not infer a reverse route, interpolate a fee, or use a default amount.

## Service interfaces

In src/services/contracts.py:
- LocationProvider.list_locations() -> list[Location]
- LocationProvider.get_location(location_id) -> Location | None
- PricingProvider.calculate(pickup, dropoff) -> PricingResult | None
- DeliveryRequestRepository.create(request) -> str

PricingProvider.calculate accepts the selected pickup and drop-off Location values and returns the configured PricingResult for that exact pair. It returns None when the pair is not configured or either location requires manual arrangement. The interface remains framework-independent and reusable by application services; PricingService supplies the default central data while allowing injected price mappings in tests.

None means the requested record/result is unavailable. Infrastructure failures should raise a specific exception and be logged; do not return fake data. DeliveryService.prepare_request raises ManualArrangementRequiredError before calling the pricing provider when either location is marked for manual arrangement.

## Module expectations

- **Locations**: accepts location IDs/domain values and returns approved Location objects. No Telegram imports.
- **Pricing**: accepts two Location values and returns PricingResult or None. Performs an exact pair lookup against central pricing data. No Telegram handlers, keyboards, FSM, or message objects.
- **Delivery request**: coordinates preparation/creation through contracts; does not implement pricing rules.
- **Telegram conversation**: owns prompts, buttons, and state; calls services and renders results. It must check the manual-arrangement flag and show the owner-contact instruction rather than proceeding to drop-off/pricing.

## Contract-change procedure

1. Explain why and which modules are affected in the GitHub issue/PR.
2. Propose the smallest compatible change.
3. Update model/interface definitions and this document.
4. Add/update contract tests.
5. Notify dependent issue owners before merge.
