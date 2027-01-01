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

The Phase 1 tracking migration adds delivery-level `paid_at`, `in_progress_at`, `assigned_courier_telegram_id`, `assigned_at`, `delivery_reported_at`, `completed_at` and `cancelled_at` fields. The earlier administrator-review migration already provides `accepted_at`. Courier ID and assignment time must either both be null or both be present, and a stored courier ID must be positive. These columns are only an assignment data foundation; courier configuration and assignment workflows remain Phase 2.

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

The customer tracking migration adds `awaiting_customer_confirmation` and enforces the allowed lifecycle transitions with a database trigger:
- `pending_payment → paid` or `cancelled`
- `paid → accepted`
- `accepted → in_progress`
- `in_progress → awaiting_customer_confirmation`
- `awaiting_customer_confirmation → completed`

Completed and cancelled are terminal states. The `transition_delivery_request_status` RPC compares the expected current status before applying a valid target status; stale or skipped transitions do not update the row. The trigger records the matching milestone timestamp and requires both courier assignment fields before a request can enter `in_progress`. The existing verified Paystack completion RPC remains responsible for moving `pending_payment → paid` atomically with payment updates and notification outbox inserts.

## Payment retry and confirmation recovery

A delivery request is saved before checkout initialization. A customer can resume the latest pending request from `/start` or use the `Retry payment` button after a checkout initialization/configuration failure. The callback reloads the request using both its ID and the Telegram customer ID and requires `pending_payment` status before restoring the email-entry flow. Each checkout retry creates a new payment attempt and reference, not another delivery request.

The request-confirmation idempotency key is a database constraint, not an FSM-only guard. If a Telegram callback is delivered more than once or more than one application instance handles it, PostgREST conflict handling returns the existing request ID instead of inserting another delivery row.

## Customer delivery queries

The `list_customer_delivery_requests` and `get_customer_delivery_request` security-definer RPCs accept both the request selector and the caller's numeric Telegram ID. They filter by `customer_telegram_id` inside PostgreSQL, returning no row for another customer's request. The list RPC supports bounded pagination and separates active statuses from completed/cancelled history. It returns only customer-facing delivery data, latest payment status and lifecycle timestamps; it excludes Telegram account identifiers and courier Telegram IDs.

The Python repository maps these results to `CustomerDeliveryRequestPage` and `CustomerDeliveryRequest`. Customer handlers must use these repository methods and must not retrieve a request by UUID alone for customer-facing views.

## Access control

RLS is enabled for delivery requests, payments, payment events, and the notification outbox. Access is revoked from `anon` and `authenticated`; the customer-read and lifecycle RPCs are executable only by `service_role`. The trusted bot server uses the service-role key. Do not add public policies for these operational records or expose the service-role credential to a client.

## Migrations and tests

The migrations are ordered by timestamp and are applied in CI to an isolated local Supabase instance. Run:

```bash
supabase start
supabase db reset
supabase test db
```

The Python suite uses fakes for Telegram, Paystack, and Supabase HTTP operations. GitHub Actions also runs Ruff, compilation, mypy, pytest, local migration application, and pgTAP assertions. No production Supabase project is contacted by these automated checks.


## Phase 1 customer tracking migration

Migration: `20270101003000_customer_delivery_tracking.sql`.

It adds lifecycle timestamps and assignment data, introduces the customer-confirmation status, installs database-side lifecycle validation, and provides owner-scoped customer list/detail RPCs. Apply it only through the normal migration workflow. The feature branch does not apply migrations to the stakeholder-owned Supabase Cloud project.

The SQL regression tests are in `supabase/tests/customer_delivery_tracking.test.sql`; Python repository behavior is covered by the unit suite using fake HTTP sessions.


## Phase 2 courier dispatch and fulfillment migration

Migration: `20270101005000_phase_2_courier_dispatch.sql`.

It creates `delivery_operation_events` as an append-only record of assignment, reassignment, courier delivery reports, customer receipt confirmations and delivery-problem reports. RLS is enabled and public/anonymous/authenticated table access is revoked; the trusted server role is granted access. The existing `payment_notification_outbox` gains a link to the operational event and a JSON notification payload. The notification type constraint and unique event/type/recipient index are extended for dispatch and fulfillment notifications.

The migration adds bounded admin dispatch RPCs and courier queue/detail RPCs. Admin lists group `accepted` requests awaiting assignment and `in_progress` requests, including those awaiting customer confirmation. Courier queue/detail RPCs always require the numeric assigned courier ID and return a projection without customer Telegram identity fields. These reads run in PostgreSQL; handlers do not load unrestricted requests and filter ownership in Python.

Assignment, reassignment, handoff reporting, receipt confirmation and exception reports are implemented as security-definer RPCs executable only by `service_role`. Each accepted action writes its operational event and any corresponding notification-outbox rows in the same database transaction. Assignment conditionally changes `accepted → in_progress` and sets the assigned courier. Reassignment checks the expected previous courier ID, requires a reason, and keeps the lifecycle in progress. Courier handoff changes `in_progress → awaiting_customer_confirmation`; customer confirmation changes `awaiting_customer_confirmation → completed`. The existing lifecycle trigger records the matching timestamps and validates these transitions.

A repeat courier handoff or customer confirmation returns the current state without adding another event or notification. Reassignment and assignment use conditional updates to reject stale actions or competing administrators. Exception reports remain attached to the delivery event history and notify each distinct configured administrator; they do not complete, cancel, or automatically reassign disputed work.

The Python tests cover the in-memory repository contract, Supabase RPC payload/response mapping, role configuration, handler workflows and outbox message construction. The pgTAP test is `supabase/tests/phase_2_courier_dispatch.test.sql`. Apply migrations locally with `supabase db reset` and run `supabase test db`. Production migration application is separate from the code deployment and must be approved and completed before deploying the branch to the production bot.


## Phase 3 support, exceptions, and operations

Migration `20270101120000_phase_3_support_and_operations.sql` adds:

- `delivery_support_issues`, with a unique `SUP-XXXXXXXX` reference, source operational event, open/resolved state, resolution text, resolving admin and timestamps. RLS is enabled and direct access is revoked from `anon` and `authenticated`.
- A trigger that creates a support issue for every new customer delivery problem, courier inability report, or generated overdue-confirmation event. Existing Phase 2 problem events are backfilled.
- Restricted RPCs for customer-owned issue-reference lookup, admin exception pagination/details, issue resolution, reminder enqueueing and the status dashboard.
- A last-reminder timestamp on `delivery_requests`, used to prevent repeated reminder insertion.
- Notification types for customer resolution outcomes and customer/admin overdue reminders. The existing leased notification outbox remains the only delivery mechanism for these messages.

`resolve_delivery_support_issue` locks the issue, checks a unique operation idempotency key, updates only the support issue, records an administrator event, and enqueues the customer outcome in one transaction. It never updates `delivery_requests.status`.

`enqueue_customer_confirmation_reminders` selects overdue requests with row locks and `SKIP LOCKED`, records an overdue event/issue, and inserts customer/admin outbox rows. It excludes requests with an unresolved customer delivery problem. It never transitions an awaiting-confirmation request to completed. The application invokes this RPC every five minutes; the configurable age threshold is `CUSTOMER_CONFIRMATION_REMINDER_HOURS`, default 24, allowed range 1–168.

The admin dashboard RPC returns counts for paid, accepted, in-progress, awaiting-customer-confirmation and completed requests, plus a bounded status page and recent operational activity. All RPC execution is service-role-only.

### Payment recovery safety

The migration creates `payments_one_pending_attempt_per_delivery_idx` as a partial unique index for rows where `status = 'pending'`. Before creating it, a migration preflight checks for historical deliveries with more than one pending attempt and raises an actionable error if any are found. Do not manually mark ambiguous attempts failed to force the migration through; reconcile them with Paystack first.

Customer status checks verify an existing provider reference and enqueue the deterministic reconciliation event. They do not initialize a new checkout. The checkout service returns the current pending authorization URL when one exists. If a second concurrent insert loses the unique-index race, it rereads and reuses that existing attempt or returns a safe retry message while it is still being prepared. If Paystack verifies an attempt as failed or abandoned, the adapter calls `mark_pending_payment_attempt_terminal`. This security-definer RPC locks the payment row and updates it only when the stored status is still `pending`; it returns no row if a successful webhook or another terminal update already won the race. The RPC is service-role-only.

Production migrations are not applied automatically by this application. Apply this migration through the approved migration workflow after review, as with the previous phases.
