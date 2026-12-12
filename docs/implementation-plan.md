# Implementation plan: project foundation

## Phase 1 — Scaffold and contracts (this branch)

- Establish uv/Python project configuration and directory layout.
- Add settings, logging, bot entry point, and router registration.
- Define shared models and module interfaces, including LocationCategory.
- Maintain all 15 approved pickup options in one central catalogue, with the ten halls represented individually.
- Add location-service methods for category lists, classification, lookup, and existence checks.
- Preserve manual-arrangement behavior for Other.
- Keep central pricing data limited to owner-confirmed amounts. Resolve individual hall selections through the existing confirmed hall-category prices.
- Document expected test scenarios and outcomes in docs/testing-scenarios.md.
- Do not add executable test files or a pytest CI step during the scaffold stage.
- Add a minimal start handler and architecture/stack/onboarding documentation.

## Phase 2 — Business data and request flow

- Implement the Telegram FSM for pickup and drop-off.
- Render pickup options from LocationProvider; do not hardcode a second list in the keyboard.
- Use LocationCategory to group or classify hall selections where the conversation requires it.
- When Other is selected, display the owner-contact instruction and end the normal request flow.
- Confirm and implement the complete approved drop-off selection catalogue; the names in the pricing table are not, by themselves, a complete catalogue.
- Use PricingProvider.calculate(pickup, dropoff) to retrieve the configured fee.
- Treat None as an unsupported/unpriced route and show a clear response; do not estimate or substitute a fee.
- Confirm any additional routes or pricing exceptions with the owner before adding them.
- Implement request persistence based on the agreed storage choice.
- Use docs/testing-scenarios.md as the behavior checklist when implementation testing is authorized in a later stage.

## Phase 3 — Integration and release readiness

- Integrate feature modules against shared contracts.
- Add expected operational error handling and observability.
- Validate the implemented behavior against the documented scenarios when executable testing is introduced.
- Review setup instructions and known limitations.

## Phase 1.5 — Repository design (this branch)

- Define `DeliveryRequestRepository` protocol in `src/services/contracts.py` (already existed).
- Implement `InMemoryDeliveryRequestRepository` in `src/repositories/delivery_request_repository.py`.
- Define `DeliveryRequestSaveError` for domain-specific error handling.
- Add unit tests for successful save, ID generation, and save failure handling.
- Document the repository contract in `docs/shared-contracts.md`.
- Document the persistence boundary in `docs/architecture.md`.
- Document testing scenarios in `docs/testing-scenarios.md`.
- No database packages or credentials introduced.
