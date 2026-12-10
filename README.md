# Arke-Delivery-Telegram-Bot

A Telegram-based delivery bot for selecting pickup and drop-off locations, retrieving the approved delivery price, and submitting delivery requests.

## Getting started

Requirements: Python 3.12+ and uv.

1. Install dependencies: uv sync
2. Copy .env.example to .env and set BOT_TOKEN.
3. Run tests: uv run pytest
4. Run lint: uv run ruff check .
5. Start the bot: uv run python src/main.py

Generate and commit uv.lock after dependency resolution so the team and CI use the same versions. Never commit your real .env or bot token.

## Approved pickup options

The owner-approved pickup options are Female Halls, Chapel, Male Halls, Cafe 1 and 2, CMSS, and Other. The list is maintained in src/data/locations/approved_pickup_locations.py; update that file rather than duplicating or editing lists in handlers.

Other requires direct arrangement with the owner through Telegram DM and cannot proceed through normal price calculation or request preparation.

## Delivery pricing

Confirmed delivery fees are maintained separately in src/data/pricing/delivery_prices.py. Each fee is keyed by the exact (pickup_id, dropoff_id) pair. PricingService performs an exact lookup; a route without a configured fee is unpriced and must not be assigned an estimated or default amount. The supplied table currently defines 14 route combinations. The destination names in that table do not define the complete drop-off selection catalogue.

## Documentation

- [Documentation guide](docs/README.md)
- [Project charter](docs/project-charter.md)
- [Initial requirements](docs/initial-requirements.md)
- [Development workflow](docs/development-workflow.md)
- [Architecture and starting point](docs/architecture.md)
- [Shared contracts](docs/shared-contracts.md)
- [Stack and tooling guide](docs/stack-and-tooling.md)
- [Developer onboarding](docs/developer-onboarding.md)
- [Implementation plan](docs/implementation-plan.md)
- [Error handling and logging conventions](docs/error-handling-and-logging.md)
