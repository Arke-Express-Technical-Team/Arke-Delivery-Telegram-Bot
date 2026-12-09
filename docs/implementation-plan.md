# Implementation plan: project foundation

## Phase 1 — Scaffold and contracts (this branch)

- Establish uv/Python project configuration and directory layout.
- Add settings, logging, bot entry point, and router registration.
- Define shared models and module interfaces.
- Add the centrally maintained approved pickup options and manual-arrangement behavior for Other.
- Add a minimal start handler and sample pricing implementation.
- Add unit test baseline and architecture/stack/onboarding documentation.

## Phase 2 — Business data and request flow

The pickup options are confirmed and maintained in src/data/locations/approved_pickup_locations.py. Remaining work is blocked on confirmation of drop-off options, price rules, required customer details, and the operational handoff after a normal request.

- Implement the Telegram FSM for pickup and drop-off.
- Render pickup options from LocationProvider; do not hardcode a second list in the keyboard.
- When Other is selected, display the owner-contact instruction and end the normal request flow.
- Implement approved drop-off handling once confirmed.
- Implement pricing data/provider and confirmed edge-case policy.
- Implement request persistence based on the agreed storage choice.
- Add conversation integration tests.

## Phase 3 — Integration and release readiness

- Integrate feature modules against shared contracts.
- Add expected operational error handling and observability.
- Run unit/integration tests and controlled Telegram test.
- Review setup instructions and known limitations.
