# Supabase persistence

## Environments

- Production uses the stakeholder-owned Supabase Cloud project.
- Development and CI use the Supabase CLI local stack.
- The bot accesses Supabase through PostgREST and database RPCs from its trusted Python server process.
- The Supabase service-role key is server-only. Never put it in Telegram messages, frontend code, public repositories, or client-side configuration.

## Local development

1. Install Docker and the Supabase CLI.
2. Start the local stack from the repository root with `supabase start`.
3. Apply the checked-in migrations to the local database with `supabase db reset`.
4. Copy the local API URL and `service_role` key printed by `supabase status` into `.env` as `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY`.
5. Set `BOT_TOKEN`, `TELEGRAM_WEBHOOK_URL`, `TELEGRAM_WEBHOOK_SECRET`, and the Paystack credentials required for the relevant flow.
6. Run `uv sync` and start the application with `uv run python src/main.py`.

The checked-in `.env.example` contains placeholders only. The local API, database, shadow database, and Studio ports are configured to avoid common local port conflicts. Do not commit a populated `.env`.

## Production deployment

Set `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` as server-side deployment secrets. Paystack API and webhook signing keys must also be server-side secrets. The service-role key must never be exposed to Telegram clients or browser code.

This feature branch does not apply migrations to Supabase Cloud. Apply the checked-in migrations through the separately approved production migration workflow after code review. Do not run `supabase db push --remote` as part of development or CI.

## Durable schema

### `delivery_requests`

Stores the Telegram customer ID and optional username, pickup/drop-off identities, exact NGN amount, and delivery lifecycle status. New requests start as `pending_payment`. The request status remains separate from the payment-attempt status.

Each request also has a customer-facing `reference_code` in the `ARK-XXXX` format (four uppercase letters or digits). The UUID `id` remains the primary key and continues to be used by payment rows, webhook metadata, callback data, and foreign keys. A database trigger generates a reference for every new insert. The generator serializes concurrent attempts for the same candidate with a transaction-scoped advisory lock, retries candidates already in use, and is backed by a unique index and a format check constraint. The migration backfills existing rows before setting the column to `NOT NULL`, so previously saved requests remain addressable by UUID and gain a human-readable reference.

The `confirmation_idempotency_key` column is nullable for backward compatibility with pre-existing requests. New Telegram confirmations set it to a stable key derived from the Telegram chat ID, customer ID, and review-message ID. A unique index ensures that repeated or concurrent confirmation updates for the same review message map to one saved request. Requests created by earlier application versions can retain a null key.

### `payments`

Stores one or more payment attempts linked to a delivery request. Each Paystack attempt has a unique provider reference and stores the customer's checkout email, provider metadata, status, and optional transaction ID. Amounts remain decimal NGN values in storage; conversion to kobo occurs only when calling the Paystack API.

### `payment_events`

Stores signed Paystack webhook payloads and their durable processing status, attempt count, lease, retry schedule, and last error. A unique provider event key makes repeated webhook delivery idempotent. The endpoint acknowledges an event only after the enqueue RPC confirms that it is durably stored (or already present).

### `payment_notification_outbox`

Stores Telegram payment-confirmation messages created in the same database transaction as the payment and delivery state changes. Its unique event/type constraint prevents duplicate outbox rows for one successful event. A separate worker claims and retries notifications without waiting for Paystack to redeliver a webhook.

## Atomic payment and webhook processing

The application uses PostgreSQL RPCs through Supabase PostgREST:

- `enqueue_paystack_webhook_event` persists the signed webhook envelope and deduplicates provider event keys.
- `claim_paystack_webhook_events` leases queued work using row locks and `FOR UPDATE SKIP LOCKED`.
- `complete_paystack_webhook_event` updates payment status, delivery status, event completion, and notification-outbox insertion in one transaction.
- Retry and notification RPCs persist backoff state, leases, sent status, and operational errors.

The Python worker verifies `charge.success` directly with Paystack before requesting atomic completion. It checks transaction reference, status, NGN currency, and exact amount in kobo. The HTTP handler does not perform Paystack verification or send Telegram messages. A valid webhook is acknowledged after durable enqueue; database failures return a non-success response so Paystack can retry.

Delivery requests move from `pending_payment` to `paid` only after the server verifies the payment. A paid delivery is not automatically accepted, started, or completed.

## Payment retry and confirmation recovery

A delivery request is saved before checkout initialization. A customer can resume the latest pending request from `/start` or use the `Retry payment` button after a checkout initialization/configuration failure. The callback reloads the request using both its ID and the Telegram customer ID and requires `pending_payment` status before restoring the email-entry flow. Each checkout retry creates a new payment attempt and reference, not another delivery request.

The request-confirmation idempotency key is a database constraint, not an FSM-only guard. If a Telegram callback is delivered more than once or more than one application instance handles it, PostgREST conflict handling returns the existing request ID instead of inserting another delivery row.

## Access control

RLS is enabled for delivery requests, payments, payment events, and the notification outbox. Access is revoked from `anon` and `authenticated`; the trusted bot server uses the service-role key and narrowly granted RPC execution. Do not add public policies for these operational records or expose the service-role credential to a client.

## Migrations and tests

The migrations are ordered by timestamp and are applied in CI to an isolated local Supabase instance. Run:

```bash
supabase start
supabase db reset
supabase test db
```

The Python suite uses fakes for Telegram, Paystack, and Supabase HTTP operations. GitHub Actions also runs Ruff, compilation, mypy, pytest, local migration application, and pgTAP assertions. No production Supabase project is contacted by these automated checks.
