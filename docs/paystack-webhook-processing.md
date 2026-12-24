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
