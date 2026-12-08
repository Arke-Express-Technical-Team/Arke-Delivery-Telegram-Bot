# Implementation plan: project foundation

## Phase 1 — Scaffold and contracts (this branch)
- Establish uv/Python project configuration and directory layout.
- Add settings, logging, bot entry point, and router registration.
- Define shared models and module interfaces.
- Add a minimal start handler and sample pricing implementation.
- Add unit test baseline and architecture/stack/onboarding documentation.

## Phase 2 — Business data and request flow
Blocked on stakeholder confirmation of locations, price rules, required customer details, and request handoff.
- Implement approved location provider.
- Implement pricing data/provider and confirmed edge-case policy.
- Implement Telegram FSM for pickup, drop-off, review, and confirmation.
- Implement request persistence based on the agreed storage choice.
- Add conversation integration tests.

## Phase 3 — Integration and release readiness
- Integrate feature modules against shared contracts.
- Add expected operational error handling and observability.
- Run unit/integration tests and controlled Telegram test.
- Review setup instructions and known limitations.
