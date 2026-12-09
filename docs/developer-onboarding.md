# Developer onboarding and first contribution

## Before coding

1. Read README, project-charter.md, and initial-requirements.md.
2. Read architecture.md, shared-contracts.md, and stack-and-tooling.md.
3. Read your assigned GitHub Issue and acceptance criteria.
4. Ask about unclear requirements before implementation.

## Work independently without architectural drift

- Stay within your assigned module unless the issue explicitly authorizes a shared-contract change.
- Use public models and Protocol interfaces; do not depend on private functions/classes in another feature.
- Read approved pickup options from LocationProvider; the source list lives in src/data/locations/approved_pickup_locations.py. Do not create a duplicate list in a handler or keyboard.
- Treat Other as a manual-arrangement option: show the owner-contact instruction and stop the normal request flow.
- Add tests and document assumptions.
- Never invent drop-off locations, prices, or operational rules.
- Propose contract changes before coding dependent behavior.

## Pull request checklist

- PR links its issue and stays in scope.
- Tests cover expected behavior and missing-data/error cases.
- uv run pytest passes.
- uv run ruff check . passes.
- No secrets, .env, or virtual environment are committed.
- Docs/contracts are updated when behavior/interfaces change.
- PR explains the design and how to test it.

## Learning culture

Explain important design choices in PR descriptions. Developers should ask questions, review one another's tests, and raise blockers early.
