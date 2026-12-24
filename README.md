# Arke-Delivery-Telegram-Bot

A Telegram-based delivery bot for selecting pickup and drop-off locations, retrieving the approved delivery price, and submitting delivery requests.

## Getting started

Requirements: Python 3.12+ and uv.

1. Install dependencies: `uv sync`.
2. Start the local database with the Supabase CLI: `supabase start`, then apply migrations with `supabase db reset`.
3. Copy `.env.example` to `.env`; set `BOT_TOKEN`, `SUPABASE_URL`, and `SUPABASE_SERVICE_ROLE_KEY` using the local values printed by `supabase status`. Set `OWNER_TELEGRAM_USERNAME` if it differs from the configured default.
4. Run lint: `uv run ruff check .`.
5. Start the bot: `uv run python src/main.py`.

Generate and commit uv.lock after dependency resolution so the team and CI use the same versions. Never commit your real .env or bot token.

## Telegram commands

The bot registers its supported commands with Telegram when it starts. The command menu currently contains:

- `/start` — Start a delivery request.

The menu is defined centrally in `src/bot/commands.py`. Only implemented commands are registered.

## Approved pickup locations

The central catalogue in src/data/locations/approved_pickup_locations.py currently returns 15 records:

- Female halls: Deborah, Lydia, Dorcas, Mary.
- Male halls: Joshua, John, Peter, Daniel, Paul, Joseph.
- Other options: Chapel, Cafe 1 and Cafe 2 (separate records), CMSS, Other.

Each hall carries a category in the shared Location model. Cafe 1 and Cafe 2 are separate records with distinct IDs. LocationService provides the full list, each category list, category lookup, and existence checks. Update the central catalogue rather than duplicating locations in handlers or other modules.

Other is marked as requiring manual arrangement. Selecting it stops the normal delivery flow and displays a button that opens the owner's Telegram chat with a prefilled message identifying the bot and the selected option. The customer reviews and sends the message manually. The owner username is configured with `OWNER_TELEGRAM_USERNAME`.

## Delivery pricing

Confirmed delivery fees are maintained separately in src/data/pricing/delivery_prices.py. Chapel-to-hall prices remain associated with the named destination IDs. Hall-to-hall prices use the confirmed female-hall/male-hall category combinations, so any individual halls in the same categories resolve against those existing group prices. No new price amounts are introduced.

A route without a confirmed price remains unpriced, and pickup and drop-off must be different locations. The Telegram flow derives destination choices from DeliveryService outcomes: Chapel pickup exposes the ten individual halls; an individual hall pickup exposes the nine other halls. Cafe 1 and Cafe 2, CMSS, and Other are not priced drop-off choices. Do not assign an estimated or default amount.

## Testing

Run `uv run ruff check .`, `uv run python -m compileall -q src tests`, `MYPYPATH=src uvx --from mypy==1.18.2 mypy --explicit-package-bases --ignore-missing-imports --follow-imports=silent src`, and `PYTHONPATH=src uv run pytest -v`. GitHub Actions runs these checks for pull requests targeting `main`.

## Documentation

- [Supabase persistence and local setup](docs/supabase-persistence.md)
- [Documentation guide](docs/README.md)
- [Project charter](docs/project-charter.md)
- [Initial requirements](docs/initial-requirements.md)
- [Development workflow](docs/development-workflow.md)
- [Architecture and starting point](docs/architecture.md)
- [Shared contracts](docs/shared-contracts.md)
- [Testing scenarios](docs/testing-scenarios.md)
- [Stack and tooling guide](docs/stack-and-tooling.md)
- [Developer onboarding](docs/developer-onboarding.md)
- [Implementation plan](docs/implementation-plan.md)
- [Error handling and logging conventions](docs/error-handling-and-logging.md)


## Paystack hosted checkout

After the customer confirms a priced delivery request, the bot saves it with status pending_payment and asks for the customer's email address. The application creates a separate pending payment attempt and initializes Paystack on the server. The customer receives a Paystack-hosted authorization URL in Telegram; the hosted page offers card and bank transfer.

The approved amount is loaded from the saved delivery request and converted from NGN to kobo only at the Paystack API boundary. Each attempt gets a unique application-generated reference, and the delivery request ID is included in Paystack metadata. The customer's email is saved against the payment attempt.

A signed Paystack webhook is received by the aiohttp server running beside Telegram polling. For charge.success, the backend verifies the transaction with Paystack and checks the reference, NGN currency, and exact amount before marking the payment successful and the delivery request paid. It does not accept or complete the delivery automatically.

Configure PAYSTACK_SECRET_KEY and PAYSTACK_WEBHOOK_SECRET as deployment secrets. Set Paystack's webhook URL to https://<your-public-host>/webhooks/paystack. The HTTP server also exposes GET /healthz and listens on PORT (8080 locally). Automated tests use mocked Paystack responses and signed webhook fixtures; a real test-mode checkout and Telegram interaction remain manual checks.
