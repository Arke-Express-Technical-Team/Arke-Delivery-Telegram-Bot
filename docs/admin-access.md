# Admin access and paid-request review

## Configure administrators

The administrator role uses a numeric Telegram ID allowlist. Configure one or more IDs in the server-side `ADMIN_TELEGRAM_USER_IDS` environment variable:

```dotenv
ADMIN_TELEGRAM_USER_IDS=123456789,987654321
```

Separate IDs with commas. Whitespace is accepted and duplicate values are removed. Values must be positive integers. Leave the setting empty to disable admin access.

Authorization uses the Telegram update's `from_user.id`, never a username. The reusable `AdminFilter` protects the admin start handler and every admin callback, and fails closed when the allowlist is empty.

Each configured administrator must open the bot and send `/start` once before receiving private notifications. Telegram does not allow a bot to initiate a private conversation with a user who has not started it. After that, an administrator's `/start` opens the operations dashboard; customers retain the existing delivery entry point.

## Displaying Telegram users

Numeric Telegram IDs remain the internal identity used by role allowlists, authorization checks, database queries, callback data, and notification routing. User-facing messages do not display those IDs. The shared `TelegramUsernameResolver` looks up each referenced user through Telegram using the internal ID, caches successful lookups, and supplies the username for admin and dispatch messages. If Telegram does not provide a username or a lookup is unavailable, the bot displays `Username unavailable`; it never substitutes the numeric ID. Usernames are display-only and are not used for authorization.

## Paid requests dashboard

The dashboard lists requests only when both conditions are true:

- `delivery_requests.status = 'paid'`
- At least one related `payments.status = 'success'`

The database functions `list_paid_delivery_requests` and `get_paid_delivery_request` apply those conditions. The dashboard is paginated and the individual view shows the customer's Telegram username, route, amount, payment status, and creation timestamp.

The Accept request action calls `accept_paid_delivery_request`. It updates only a request that is still `paid` and has a successful payment attempt. The database records `accepted_by_telegram_id` and `accepted_at`. The conditional update is the concurrency boundary: PostgreSQL serializes competing updates to the same row and re-checks `status = 'paid'` after the winning transaction commits. Only one administrator can change the request from `paid` to `accepted`. A retry by that same winning administrator returns the original accepted result without updating the row again; a different administrator receives a handled-state response and cannot replace the original administrator or timestamp.

## Admin notifications

The Paystack webhook worker passes the configured numeric administrator IDs to the atomic completion RPC. When a verified payment changes a delivery from `pending_payment` to `paid`, the same database transaction queues the existing customer payment confirmation and one `admin_paid_request` outbox row per distinct administrator ID.

No administrator notification is queued for request creation, checkout initialization, pending/failed payment, cancellation, unverified webhooks, repeated completion, or a request that did not transition to `paid`.

Both customer and administrator messages use the durable outbox worker, including its retry and lease handling. Telegram delivery is at-least-once: a process crash after Telegram accepts a notification but before the database records it as sent can cause a repeat.

## Customer acceptance notifications

When an administrator accepts a paid request, the database transaction changes the request from `paid` to `accepted`, records `accepted_by_telegram_id` and `accepted_at`, and queues one `delivery_accepted` notification for the customer. The outbox worker sends the configured Telegram message and uses the existing lease, retry, and delivery tracking behavior.

The notification is queued only for the administrator who wins the conditional status update. Repeated clicks by that same administrator are idempotent and do not add another notification; a competing administrator cannot change the accepted request or enqueue a second message. As with the existing outbox, delivery is at-least-once if Telegram accepts a message but the worker crashes before recording it as sent.

## Courier access and dispatch

Configure courier roles with the server-side numeric allowlist:

```dotenv
COURIER_TELEGRAM_USER_IDS=555666777,888999000
```

Whitespace is accepted and duplicate IDs are removed. Every value must be a positive numeric Telegram ID. An empty value disables courier access. Authorization uses `from_user.id`; usernames are not used for role checks. The reusable `CourierFilter` protects courier callbacks and entry points. A courier should open the bot and send `/start` before an administrator assigns a delivery, because Telegram bots cannot initiate a private conversation with a user who has not started the bot.

Administrators see accepted requests awaiting dispatch and deliveries in progress from the admin dashboard. Selecting a configured courier assigns the request and changes its status from `accepted` to `in_progress` immediately. There is no separate courier-acceptance step. When no courier IDs are configured, the dispatch screen explains how to configure them. A conditional update prevents two administrators from assigning the same accepted request to different couriers.

The courier menu provides an active queue, request route/fee details, and completed history. Courier query RPCs filter by the assigned numeric courier ID in PostgreSQL and return a courier-safe projection without customer Telegram identity fields. Reassignment requires a reason, uses the expected current courier as a compare-and-set condition, preserves `in_progress`, revokes the previous courier's access, and notifies both affected couriers.

The replacement must differ from the currently assigned courier. If no other courier is configured, the bot explains how to add one before starting reassignment.

When the courier reports handoff, the request changes to `awaiting_customer_confirmation`; the customer receives Confirm receipt and Report a problem actions. Confirm receipt is owner-scoped and changes the request to `completed`, recording `completed_at`. The customer, assigned courier and each configured administrator receive completion notifications. A customer problem report or courier inability-to-deliver report is recorded as an operational event and sent to administrators without silently completing, cancelling, or reassigning the request. Resolution workflows remain in the Phase 3 backlog.

Operational state changes, audit events and notification-outbox entries are created in one PostgreSQL transaction. Telegram delivery continues through the existing leased/retrying outbox worker. Delivery is at-least-once if Telegram accepts a message and the process fails before the outbox row is marked sent.

## Migrations and deployment

The admin-review migration is `supabase/migrations/20261231100000_paid_request_admin_review.sql`; the customer-acceptance notification migration is `supabase/migrations/20261231104100_delivery_acceptance_notification.sql`. Apply both by running `supabase db reset` locally, then `supabase test db`.

Production migration application remains a separately approved operation. Apply the migration to the stakeholder-owned Supabase project before deploying the application branch that calls the new RPCs. Keep `SUPABASE_SERVICE_ROLE_KEY`, Paystack secrets, and the admin ID allowlist server-side; do not expose them to Telegram clients or browser code.
