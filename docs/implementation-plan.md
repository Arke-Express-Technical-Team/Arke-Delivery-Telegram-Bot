# Implementation plan: project foundation

## Phase 1 — Scaffold and contracts (this branch)

- Establish uv/Python project configuration and directory layout.
- Add settings, logging, bot entry point, and router registration.
- Define shared models and module interfaces.
- Add the centrally maintained approved pickup options and manual-arrangement behavior for Other.
- Add central pricing data for the exact pickup/drop-off combinations confirmed by the owner.
- Implement PricingService as a reusable exact-pair lookup with no fallback price.
- Add unit tests for configured routes, missing routes, and manual-arrangement locations.
- Add a minimal start handler and architecture/stack/onboarding documentation.

## Phase 2 — Business data and request flow

The current price list confirms Chapel-to-named-destination fees and four hall-to-hall fees. These are maintained in src/data/pricing/delivery_prices.py. The pickup options remain maintained in src/data/locations/approved_pickup_locations.py.

- Implement the Telegram FSM for pickup and drop-off.
- Render pickup options from LocationProvider; do not hardcode a second list in the keyboard.
- When Other is selected, display the owner-contact instruction and end the normal request flow.
- Confirm and implement the complete approved drop-off selection catalogue; the names in the pricing table are not, by themselves, a complete catalogue.
- Use PricingProvider.calculate(pickup, dropoff) to retrieve the exact configured fee.
- Treat None as an unsupported/unpriced route and show a clear response; do not estimate or substitute a fee.
- Confirm any additional routes or pricing exceptions with the owner before adding them.
- Implement request persistence based on the agreed storage choice.
- Add conversation integration tests.

## Phase 3 — Integration and release readiness

- Integrate feature modules against shared contracts.
- Add expected operational error handling and observability.
- Run unit/integration tests and controlled Telegram test.
- Review setup instructions and known limitations.
