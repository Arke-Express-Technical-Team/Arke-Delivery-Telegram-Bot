# Supabase persistence

## Environments

- Production uses the stakeholder-owned Supabase Cloud project.
- Development uses the Supabase CLI local stack.
- The bot talks to Supabase through the REST API from its trusted Python server process.
- The Supabase service-role key is server-only. Never put it in Telegram messages, frontend code, public repositories, or client-side configuration.

## Local development

1. Install Docker and the Supabase CLI.
2. Start the local stack from the repository root with `supabase start`.
3. Apply the checked-in migrations to the local database with `supabase db reset`.
4. Copy the local API URL and `service_role` key printed by `supabase status` into the local `.env` as `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`.
5. Set `BOT_TOKEN` and `OWNER_TELEGRAM_USERNAME`, then run `uv sync` and `uv run python src/main.py`.

The checked-in `.env.example` contains placeholders only. The local API, database, shadow database, and Studio ports are set to 65431, 65432, 65430, and 65433 to avoid common local port conflicts. Do not commit a populated `.env`.

## Production

Set `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` as server-side deployment secrets. Do not run `supabase db push --remote` or otherwise apply this migration to Supabase Cloud as part of this PR. Production migration rollout requires a separate, explicitly approved deployment step.

## Schema

- `delivery_requests` stores the Telegram customer ID, optional username, selected pickup/drop-off identities, exact NGN amount, and delivery lifecycle status. New requests start as `pending_payment`.
- `payments` stores one or more payment attempts linked to a delivery request. The Paystack reference is unique; provider transaction IDs are unique when present. Amounts remain decimal NGN values in storage. Convert to kobo only at the future Paystack API boundary.
- `payment_events` stores provider webhook/event payloads for idempotent processing and auditability.

Delivery status and payment status are separate state machines. A successful payment must not itself imply that a delivery has been accepted or completed.

All three tables have RLS enabled. Access is revoked from `anon` and `authenticated`; the trusted bot server uses the service-role key. Do not add public policies for these operational records.

## Scope of this change

This foundation makes confirmed delivery requests durable and creates the payment and webhook-event schema. It does not initialize Paystack transactions, receive webhooks, mark payments successful, or change the Telegram payment flow. Those behaviors are a separate feature.


## Paystack checkout persistence

The migration 20261224143000_add_payment_customer_email.sql adds nullable customer_email to the payments table, keeping earlier payment attempts compatible. New Paystack attempts persist the email supplied by the customer. The delivery price remains stored as a decimal NGN amount; only the outbound Paystack request uses kobo.

Set PAYSTACK_SECRET_KEY and PAYSTACK_WEBHOOK_SECRET as server-side deployment secrets. The API secret key is used for transaction initialization and verification. The distinct whsec_ signing secret is used to validate the modern Paystack-Signature webhook. The app retains support for the legacy x-paystack-signature header with the API secret key.

The shared aiohttp process serves Telegram updates at POST /webhooks/telegram, Paystack events at POST /webhooks/paystack, and GET /healthz. Configure TELEGRAM_WEBHOOK_URL and TELEGRAM_WEBHOOK_SECRET as server-side settings, register the public HTTPS Telegram URL, and set PORT to the hosting platform's assigned port. No production Supabase migration is applied by this code change; apply the new migration through the separately approved production migration process.


## Telegram webhook hosting

The application is webhook-only. Its existing aiohttp server receives Telegram updates and Paystack payment events on separate routes. Set TELEGRAM_WEBHOOK_URL to the full public HTTPS address ending in /webhooks/telegram and set TELEGRAM_WEBHOOK_SECRET to a unique random URL-safe secret of at least 32 characters. Configure HTTP_HOST=0.0.0.0 and use the hosting platform PORT.

At startup, the bot registers the Telegram webhook and preserves pending updates. The endpoint validates Telegram's secret-token header and dispatches the update through the existing aiogram dispatcher with the same application dependencies. There is no long-polling fallback.
