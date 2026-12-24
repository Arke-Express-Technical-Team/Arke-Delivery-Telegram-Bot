# Paystack webhook processing and notification delivery

## Request path

The Paystack endpoint lives on the existing aiohttp application at
POST /webhooks/paystack. It validates the configured signature and event
envelope, computes a stable SHA-256 event key from the exact request body, and
persists the complete payload through the enqueue_paystack_webhook_event
Supabase RPC. The endpoint returns HTTP 200 only after that insert (or duplicate
lookup) succeeds. Invalid signatures and payloads are rejected; database errors
return a non-2xx response so Paystack can retry.

The HTTP request does not call Paystack's verification API and does not send a
Telegram message.

## Durable processing

PaystackWebhookWorker polls the queue after application startup. PostgreSQL
claims rows with FOR UPDATE SKIP LOCKED and a two-minute lease. A worker that
crashes leaves a recoverable lease; another worker can reclaim the event after
the lease expires. Retryable failures return to received with exponential
backoff. Events reaching ten attempts become failed and require operational
inspection.

For charge.success, the worker loads the matching payment and verifies the
transaction directly with Paystack. It checks the provider reference, success
status, NGN currency, and exact amount in kobo before asking PostgreSQL to
complete the event.

## Atomic completion

complete_paystack_webhook_event runs as one PostgreSQL transaction. It locks
the event and payment, then applies the payment status, delivery status,
processed-event marker, and notification-outbox insert together. A rollback
leaves all four unchanged. Repeated completion is idempotent. Delivery requests
are moved only from pending_payment to paid; payment and delivery lifecycles
remain separate.

The event's unique provider key prevents repeated webhook deliveries from
creating additional queue rows. Database row locks and SKIP LOCKED coordinate
multiple app instances without relying on in-process locks.

## Telegram notification outbox

When a delivery transitions to paid, the same transaction inserts one
payment_success row into payment_notification_outbox. The worker claims
outbox rows with leases, sends the Telegram message, and marks successful
deliveries as sent. Failures are retried with exponential backoff; after
twenty attempts the row is marked failed for inspection. A notification
failure never requires Paystack to send the webhook again.

Telegram delivery is at-least-once: a process crash after Telegram accepts a
message but before the database records sent can result in a repeated message
after the lease expires. Telegram's send-message API does not provide an
idempotency key for this operation.

## Operations

Apply the new migration using the normal Supabase migration workflow before
deploying the application version that uses these RPCs. The application uses
the existing SUPABASE_SERVICE_ROLE_KEY server-side; do not expose it to
clients. Monitor payment_events for rows in failed and
payment_notification_outbox for rows in failed. The stored last_error,
attempts, and timestamps provide the first-level investigation trail.

Run the local database tests with supabase db reset followed by
supabase test db. The Python test suite covers request acknowledgement,
signature rejection, RPC request construction, worker verification, and
notification retry behaviour.


## Delivery confirmation idempotency

A delivery confirmation callback uses a stable key composed from the Telegram
customer ID and the Telegram message ID of the review message. Repeated callback
updates for that same review message therefore share one key. The
`delivery_requests.confirmation_idempotency_key` unique index is the
cross-process concurrency boundary; it is not dependent on an in-memory lock
or aiogram FSM state.

The repository inserts with PostgREST conflict handling. If another request
already owns the key, it retrieves and returns that row's ID. A key is not
reused for a different review message. The review state is retained after a
persistence failure so that retrying the same confirmation message uses the
same key. The key is scoped to a Telegram user and message ID.

## Payment retry and request recovery

The delivery request is saved before checkout initialization. A customer can
resume the latest pending-payment request from `/start`, or use the
`Retry payment` button after an initialization/configuration failure. The
callback reloads the request from Supabase and verifies both the Telegram
customer ID and `pending_payment` status before restoring the email-entry
state. It does not trust the request ID embedded in callback data by itself.

Every retry creates a new payment attempt with a new Paystack reference; it
does not create a second delivery request. Existing failed initialization
attempts remain available for audit. When Paystack configuration is
temporarily unavailable, the button preserves a way to resume the saved
request after configuration is restored. Recovery after a process restart
does not depend on MemoryStorage retaining the previous FSM state.

## Verification scenarios

The Python regression tests cover repeated/concurrent confirmation saves,
mismatched key reuse, recovery scoped to the customer, pending-only resume,
the payment retry keyboard, and the Supabase conflict-insert/read-existing-ID
path. The local Supabase pgTAP test checks the unique confirmation index,
duplicate insert behavior, duplicate webhook event intake, and that a second
worker cannot claim an event while the first worker's lease is active. The
existing payment persistence pgTAP suite continues to cover atomic completion
and rollback between payment, delivery, event, and notification-outbox writes.
