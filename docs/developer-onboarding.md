# Developer onboarding and first contribution

## Before coding

1. Read README, project-charter.md, and initial-requirements.md.
2. Read architecture.md, shared-contracts.md, testing-scenarios.md, and stack-and-tooling.md.
3. Read your assigned GitHub Issue and acceptance criteria.
4. Ask about unclear requirements before implementation.

## Work independently without architectural drift

- Stay within your assigned module unless the issue explicitly authorizes a shared-contract change.
- Use public models and Protocol interfaces; do not depend on private functions/classes in another feature.
- Read approved pickup options from LocationProvider; the source list lives in src/data/locations/approved_pickup_locations.py. Do not create a duplicate list in a handler or keyboard.
- Use LocationCategory to identify female halls, male halls, and other locations.
- Treat Other as a manual-arrangement option: show the owner-contact instruction and stop the normal request flow.
- Retrieve delivery fees through PricingProvider.calculate(pickup, dropoff). Confirmed fee data lives in src/data/pricing/delivery_prices.py; do not hardcode amounts in handlers or service logic.
- A missing price means the route is not configured. Handle the None result clearly; do not estimate a fee or infer a reverse route.
- Derive available drop-off choices through DeliveryService and show only configured priced routes. Do not invent prices or reverse routes.
- Propose contract changes before coding dependent behavior.

## Validation policy

Add focused tests for feature behavior and relevant service integration. Before opening or updating a PR, run `uv run ruff check .`, `uv run python -m compileall -q src tests`, `MYPYPATH=src uvx --from mypy==1.18.2 mypy --explicit-package-bases --ignore-missing-imports --follow-imports=silent src`, and `PYTHONPATH=src uv run pytest -v`. GitHub Actions repeats lint, compilation, type checking, and tests for pull requests targeting `main`. Controlled Telegram testing requires valid development bot credentials; never expose BOT_TOKEN.

## Pull request checklist

- PR links its issue and stays in scope.
- The documented scenarios affected by the change are updated.
- uv run ruff check . passes.
- No secrets, .env, or virtual environment are committed.
- Docs/contracts are updated when behavior/interfaces change.
- PR explains the design and how the behavior can be validated against the documented scenarios.

## Learning culture

Explain important design choices in PR descriptions. Developers should ask questions, review one another's work, and raise blockers early.
