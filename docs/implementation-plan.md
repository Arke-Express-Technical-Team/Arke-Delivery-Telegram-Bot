# Implementation plan: project foundation

## Phase 1 — Scaffold and contracts

- Establish uv/Python project configuration and directory layout.
- Add settings, logging, bot entry point, and router registration.
- Define shared models and module interfaces, including LocationCategory.
- Maintain the currently approved pickup options in one central catalogue, with the ten halls represented individually. The source currently returns 15 records, with Cafe 1 and Cafe 2 represented as separate location records. Do not combine them.
- Add location-service methods for category lists, classification, lookup, and existence checks.
- Preserve manual-arrangement behavior for Other.
- Keep central pricing data limited to owner-confirmed amounts. Resolve individual hall selections through the existing confirmed hall-category prices.
- Document expected test scenarios and outcomes in docs/testing-scenarios.md.
- Add executable unit tests and run linting, application compilation, and pytest in CI.
- Add a minimal start handler and architecture/stack/onboarding documentation.

## Phase 1.5 — Repository design

- Define `DeliveryRequestRepository` protocol in `services/contracts.py` (already existed).
- Implement `InMemoryDeliveryRequestRepository` in `repositories/delivery_request_repository.py`.
- Define `DeliveryRequestSaveError` for domain-specific error handling.
- Add unit tests for successful save, ID generation, and save failure handling.
- Document the repository contract in `docs/shared-contracts.md`.
- Document the persistence boundary in `docs/architecture.md`.
- Document testing scenarios in `docs/testing-scenarios.md`.
- No database packages or credentials introduced.

## Phase 2 — Business data and request flow

- Implement the Telegram FSM for pickup and drop-off.
- Render pickup options from LocationProvider; do not hardcode a second list in the keyboard.
- Use LocationCategory to group or classify hall selections where the conversation requires it.
- When Other is selected, display the owner-contact instruction and end the normal request flow.
- Derive drop-off choices by using DeliveryService.prepare_request for provider locations; show only destinations with configured prices.
- Preserve individual hall identities and reuse PricingService's existing category mapping for hall-to-hall fees.
- Treat None as an unsupported/unpriced route and show a clear response; do not estimate or substitute a fee.
- Confirm any additional routes or pricing exceptions with the owner before adding them.
- Save requests only after explicit customer confirmation through the existing DeliveryRequestRepository. The current in-memory implementation is temporary and non-durable.
- Use docs/testing-scenarios.md as the behavior checklist during feature implementation and integration testing.

## Phase 3 — Integration and release readiness

- Integrate feature modules against shared contracts.
- Add expected operational error handling and observability.
- Validate implemented behavior against the documented scenarios using the project's executable test suite.
- Review setup instructions and known limitations.
