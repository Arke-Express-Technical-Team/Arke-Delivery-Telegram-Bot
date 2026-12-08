# Arke-Delivery-Telegram-Bot

A Telegram-based delivery bot for selecting pickup and drop-off locations, calculating the approved delivery price, and submitting delivery requests.

## Getting started

Requirements: Python 3.12+ and uv.

1. Install dependencies: `uv sync`
2. Copy `.env.example` to `.env` and set `BOT_TOKEN`.
3. Run tests: `uv run pytest`
4. Run lint: `uv run ruff check .`
5. Start the bot: `uv run python src/main.py`

Generate and commit `uv.lock` after dependency resolution so the team and CI use the same versions. Never commit your real `.env` or bot token.

## Documentation

- [Project charter](docs/project-charter.md)
- [Initial requirements](docs/initial-requirements.md)
- [Development workflow](docs/development-workflow.md)
- [Architecture and starting point](docs/architecture.md)
- [Shared contracts](docs/shared-contracts.md)
- [Stack and tooling guide: uv, pip, and pyproject.toml](docs/stack-and-tooling.md)
- [Developer onboarding](docs/developer-onboarding.md)
- [Implementation plan](docs/implementation-plan.md)
- [Error handling and logging conventions](docs/error-handling-and-logging.md)

Approved locations, pricing, and request handoff must be confirmed by the business representative before implementation is finalized.
