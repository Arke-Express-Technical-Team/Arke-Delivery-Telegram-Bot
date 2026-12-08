# Shared contracts and module boundaries

These interfaces are the integration baseline. Discuss changes before dependent modules implement against them.

## Domain models
In src/models/delivery.py:
- Location(id: str, name: str): stable ID plus display name; use IDs in logic.
- PricingResult(amount: Decimal, currency: str = "NGN"): money uses Decimal, not float.
- DeliveryRequest(pickup, dropoff, price): prepared request payload.
- RequestStatus: initial vocabulary; persistence and transitions are not implemented.

## Service interfaces
In src/services/contracts.py:
- LocationProvider.list_locations() -> list[Location]
- LocationProvider.get_location(location_id) -> Location | None
- PricingProvider.calculate(pickup, dropoff) -> PricingResult | None
- DeliveryRequestRepository.create(request) -> str

None means the record/result is unavailable. Infrastructure failures should raise a specific exception and be logged; do not return fake data.

## Module expectations
- **Locations**: accepts location IDs/domain values and returns approved Location objects. No Telegram imports.
- **Pricing**: accepts two Location values and returns PricingResult or None. No Telegram handlers, keyboards, FSM, or message objects.
- **Delivery request**: coordinates preparation/creation through contracts; does not implement pricing rules.
- **Telegram conversation**: owns prompts, buttons, and state; calls services and renders results. It does not calculate prices or query storage directly.

## Contract-change procedure
1. Explain why and which modules are affected in the GitHub issue/PR.
2. Propose the smallest compatible change.
3. Update model/interface definitions and this document.
4. Add/update contract tests.
5. Notify dependent issue owners before merge.
