# Arke-Delivery-Telegram-Bot

A Telegram-based delivery bot for selecting pickup and drop-off locations, retrieving the approved delivery price, and submitting delivery requests. Each saved request receives a customer-facing reference such as `ARK-7K3F`; its UUID remains the internal primary key used for payment and webhook relationships.

## Getting started

Requirements: Python 3.12+ and uv.

1. Install dependencies: `uv sync`.
2. Start the local database with the Supabase CLI: `supabase start`, then apply migrations with `supabase db reset`.
3. Copy `.env.example` to `.env`; set `BOT_TOKEN`, `SUPABASE_URL`, and `SUPABASE_SERVICE_ROLE_KEY` using the local values printed by `supabase status`. Set `OWNER_TELEGRAM_USERNAME` if it differs from the configured default.
4. Set `TELEGRAM_WEBHOOK_URL` to the public HTTPS URL ending in `/webhooks/telegram`, and set `TELEGRAM_WEBHOOK_SECRET` to a unique random value of at least 32 URL-safe characters.
5. Run lint: `uv run ruff check .`.
6. Start the bot: `uv run python src/main.py`.

Telegram webhooks require a publicly reachable HTTPS address. For local end-to-end testing, expose the local HTTP server through a trusted HTTPS development tunnel and use that public URL in TELEGRAM_WEBHOOK_URL. The application will not fall back to long polling when webhook configuration is missing.

The application runs one aiohttp server for Telegram updates, Paystack events, and health checks. On startup it registers the Telegram webhook using the configured URL and secret token. It preserves pending Telegram updates and does not call getUpdates or start long polling. A background worker processes durable Paystack events and a Telegram notification outbox.

Generate and commit uv.lock after dependency resolution so the team and CI use the same versions. Never commit your real .env, webhook secrets, Paystack keys, or bot token.

## Telegram commands

The bot registers its supported commands with Telegram when it starts. The command menu currently contains:

- `/start` — Open the customer entry point, administrator dashboard or courier menu according to the configured numeric Telegram role.

The menu is defined centrally in `src/bot/commands.py`. Only implemented commands are registered.

## Courier dispatch and fulfillment

Configure the server-side numeric courier allowlist using `COURIER_TELEGRAM_USER_IDS` (comma-separated positive Telegram IDs). Keep it empty to disable courier access. Each courier must open the bot and send `/start` before an administrator can assign work. Admins assign accepted requests from the dispatch queue; assignment starts the delivery immediately. Couriers can view their active work and completed history, report handoff, or submit an inability-to-deliver reason. Customers confirm receipt or report a problem using the message sent after courier handoff.

Assignment, reassignment, handoff, customer confirmation and exception reporting use the Phase 2 Supabase RPCs and the existing durable notification outbox. Apply `supabase/migrations/20270101005000_phase_2_courier_dispatch.sql` to the target database before deploying this code. Production migrations are not applied automatically by the bot.

## Approved pickup locations

The central catalogue in src/data/locations/approved_pickup_locations.py currently returns 15 records:

- Female halls: Deborah, Lydia, Dorcas, Mary.
- Male halls: Joshua, John, Peter, Daniel, Paul, Joseph.
- Other options: Chapel, Cafe 1 and Cafe 2 (separate records), CMSS, Other.

Each hall carries a category in the shared Location model. Cafe 1 and Cafe 2 are separate records with distinct IDs. LocationService provides the full list, each category list, category lookup, and existence checks. Update the central catalogue rather than duplicating locations in handlers or other modules.

Other is marked as requiring manual arrangement. Selecting it stops the normal delivery flow and displays a button that opens the owner's Telegram chat with a prefilled message identifying the bot and the selected option. The customer reviews and sends the message manually. The owner username is configured with `OWNER_TELEGRAM_USERNAME`.

## Delivery pricing

Confirmed delivery fees are maintained separately in src/data/pricing/delivery_prices.py. Chapel-to-hall prices remain associated with the named destination IDs. Hall-to-hall prices use the confirmed female-hall/male-hall category combinations, so individual halls resolve against those existing group prices.

Cafe 1 and Cafe 2 also have owner-confirmed, pickup-specific prices. Cafe 1 to Chapel costs NGN 900; to Deborah, Lydia, Dorcas, or Mary costs NGN 850; and to Joshua, Peter, Daniel, Paul, or Joseph costs NGN 800. Cafe 2 to Chapel, Deborah, Lydia, Dorcas, Mary, or Joshua costs NGN 900; to Peter, Paul, or Joseph costs NGN 1,000; and to Daniel costs NGN 1,050. These are exact routes: no price is inferred for John, CMSS, any other unlisted destination, or a reverse route with Cafe 1 or Cafe 2 as drop-off.

A route without a confirmed price remains unpriced, and pickup and drop-off must be different locations. The Telegram flow derives destination choices from DeliveryService outcomes and displays only configured routes. Do not assign an estimated or default amount.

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
- [Paystack webhook processing and notification delivery](docs/paystack-webhook-processing.md)


## Paystack hosted checkout

After the customer confirms a priced delivery request, the bot saves it with status pending_payment and asks for the customer's email address. The application creates a separate pending payment attempt and initializes Paystack on the server. The customer receives a Paystack-hosted authorization URL in Telegram; the hosted page offers card and bank transfer.

The approved amount is loaded from the saved delivery request and converted from NGN to kobo only at the Paystack API boundary. Each attempt gets a unique application-generated reference, and both the delivery request UUID and human-readable `ARK-XXXX` reference are included in Paystack metadata. The customer's email is saved against the payment attempt.

A signed Paystack webhook is received by the same aiohttp server that receives Telegram updates. The endpoint verifies the signature and durably queues the event before acknowledging it. A background worker verifies charge.success transactions with Paystack and checks the reference, NGN currency, and exact amount. A single PostgreSQL RPC transaction then updates the payment, moves the delivery request to paid, marks the event processed, and inserts a Telegram notification into the durable outbox. Notifications are sent and retried independently. The bot does not accept or complete the delivery automatically.

Configure PAYSTACK_SECRET_KEY and PAYSTACK_WEBHOOK_SECRET as deployment secrets. Set Paystack's webhook URL to https://<your-public-host>/webhooks/paystack. The HTTP server also exposes GET /healthz and listens on PORT (8080 locally). Automated tests use mocked Paystack responses and signed webhook fixtures; a real test-mode checkout and Telegram interaction remain manual checks.


## Telegram webhook deployment

Configure these server-side environment variables:

- TELEGRAM_WEBHOOK_URL: the full public HTTPS URL, for example https://your-service.onrender.com/webhooks/telegram.
- TELEGRAM_WEBHOOK_SECRET: a unique 32–256 character value containing only letters, numbers, underscores, or hyphens.
- HTTP_HOST: 0.0.0.0.
- PORT: the port assigned by the hosting platform.

Telegram sends updates to POST /webhooks/telegram. The server checks the X-Telegram-Bot-Api-Secret-Token header before parsing and dispatching an update. The same aiohttp app continues to receive Paystack events at POST /webhooks/paystack and serves GET /healthz.

The bot registers its webhook on startup using the configured secret and the update types used by its routers. It does not delete the webhook during ordinary shutdown, so Telegram can retry queued updates after a temporary deployment restart.
