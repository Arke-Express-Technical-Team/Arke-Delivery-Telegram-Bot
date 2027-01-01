# Testing Scenarios

This document records the expected behavior for the implemented services and Telegram application. Unit tests should use fake providers and repositories where possible; live Telegram credentials are not required for unit tests.

## 1. Approved location catalogue

| Scenario | Expected outcome |
|---|---|
| Request all approved locations | Exactly 15 records are returned, including separate Cafe 1 and Cafe 2 records. |
| Inspect female halls | Deborah, Lydia, Dorcas, and Mary are returned, each classified as FEMALE_HALL. |
| Inspect male halls | Joshua, John, Peter, Daniel, Paul, and Joseph are returned, each classified as MALE_HALL. |
| Inspect other locations | Chapel, Cafe 1, Cafe 2, CMSS, and Other are returned, each classified as OTHER. |
| Retrieve a known location ID | The matching Location record is returned. |
| Retrieve an unknown location ID | None is returned by LocationService. |
| Check a known location ID | True is returned. |
| Check an unknown location ID | False is returned. |
| Classify a known hall ID | Its correct female or male hall category is returned. |
| Classify a non-hall location | OTHER is returned. |
| Classify an unknown ID | None is returned. |

## 2. Application input validation

| Scenario | Expected outcome |
|---|---|
| Resolve a valid location ID through `resolve_location` | The exact Location returned by LocationProvider is returned. |
| Resolve an empty, whitespace-only, or non-string ID | InvalidLocationError is raised before provider lookup. |
| Resolve an unknown location ID | InvalidLocationError is raised when LocationProvider returns None. |
| LocationProvider raises an infrastructure exception | The original exception propagates to the application error boundary; it is not misreported as invalid input. |
| Invalid input is supplied to a downstream operation | The invalid value is rejected before pricing or repository persistence. |

## 3. Manual-arrangement behavior

| Scenario | Expected outcome |
|---|---|
| Retrieve Other | The location has requires_manual_arrangement=True. |
| Select Other in the delivery flow | The owner-contact instruction and a contact button are shown; the normal flow stops. |
| Select the owner-contact button | Telegram opens the configured owner chat with a prefilled message identifying the Arke Express bot and the Other pickup choice. The user must review and send it. |
| Prepare a request with Other as pickup | ManualArrangementRequiredError is raised before pricing is called. |
| Prepare a request with Other as drop-off | ManualArrangementRequiredError is raised before pricing is called. |
| Call PricingService directly with Other | None is returned, even if a matching price mapping is present. |

## 4. Pricing behavior

| Scenario | Expected outcome |
|---|---|
| Chapel to Deborah, Lydia, Mary, or Dorcas | Returns the existing confirmed fee for that named destination. |
| Chapel to John, Peter, Joseph, Joshua, or Paul | Returns ₦900. |
| Chapel to Daniel | Returns ₦950. |
| Any female hall to any female hall | Uses the confirmed female-to-female category fee of ₦700. |
| Any male hall to any male hall | Uses the confirmed male-to-male category fee of ₦800. |
| Any female hall to any male hall | Uses the confirmed female-to-male category fee of ₦850. |
| Any male hall to any female hall | Uses the confirmed male-to-female category fee of ₦850. |
| A non-hall pair without an exact configured price | Returns None. |
| Cafe 1 to Chapel | Returns NGN 900. |
| Cafe 1 to Deborah, Lydia, Dorcas, or Mary | Returns NGN 850. |
| Cafe 1 to Joshua, Peter, Daniel, Paul, or Joseph | Returns NGN 800. |
| Cafe 2 to Chapel, Deborah, Lydia, Dorcas, Mary, or Joshua | Returns NGN 900. |
| Cafe 2 to Peter, Paul, or Joseph | Returns NGN 1,000. |
| Cafe 2 to Daniel | Returns NGN 1,050. |
| Cafe 1 or Cafe 2 to John, CMSS, or another unlisted destination | Returns None; no amount is estimated. |
| Cafe 1 or Cafe 2 used as a drop-off | Returns None; reverse routes are not inferred. |
| CMSS used as pickup or drop-off | Returns None; no amount is estimated. |
| A route has no exact or confirmed category price | Returns None. |
| A manual-arrangement location is part of a route | No price is returned. |
| A price is configured for an exact pair | Exact pair takes precedence over category fallback. |

The hall-category scenarios validate reuse of the four existing confirmed group prices. They do not authorize new fee amounts.

## 5. Delivery and conversation behavior

| Scenario | Expected outcome |
|---|---|
| Prepare a request for two normal locations with a configured price | A DeliveryRequest is prepared with the selected locations and exact PricingResult. |
| Prepare a request for an unpriced route | No DeliveryRequest is prepared. |
| Supply an unknown pickup or drop-off ID at the application boundary | Input is rejected with a clear corrective response. |
| Select a hall | The individual hall identity is retained; its category is available to dependent services. |
| Change a selected location before confirmation | The request summary and price reflect the latest valid selections. |
| Select Other | Owner-contact instruction and a button to message the configured owner are displayed; normal request flow stops. |
| Select a pickup with configured prices | The bot displays only provider locations for which DeliveryService prepares a priced request. |
| Select Chapel as pickup | The ten individual halls are offered as priced drop-off choices. |
| Select an individual hall as pickup | The nine other individual halls are offered using the confirmed hall-category pricing fallback. |
| Select Cafe 1 as pickup | Chapel and the nine listed hall destinations are offered with Cafe 1 prices. |
| Select Cafe 2 as pickup | Chapel and the nine listed hall destinations are offered with Cafe 2 prices. |
| Select CMSS as pickup | No drop-off choices are offered because no configured route price exists. |
| Select Other as pickup | The owner-contact message is displayed and the normal flow ends. |
| Select a drop-off with no configured price | The route is rejected without inventing or substituting a fee. |
| Select a hall-to-hall route | The exact individual hall identities are preserved and the category price is returned by PricingService. |
| Select the same pickup as drop-off | The combination is rejected before pricing or persistence. |
| Review a prepared request | The summary shows the selected pickup, drop-off, and exact PricingResult amount/currency. |
| Change pickup or drop-off before confirmation | The available destinations, prepared request, and displayed price are recalculated. |
| Confirm a reviewed request | Repository create is called exactly after explicit confirmation. |
| Repository create returns an ID | The bot displays success and the returned reference. |
| Repository create raises DeliveryRequestSaveError | The bot displays a safe failure response and does not claim success. |

## 5.1 Payment choice and request cancellation

| Scenario | Expected outcome |
|---|---|
| Confirm a reviewed delivery request | The request is persisted as `pending_payment`; the bot shows **Pay now** and **Cancel request** buttons instead of immediately asking for an email. |
| Select Pay now | The bot verifies request ownership and pending status, then prompts for the Paystack email with a Cancel request button. |
| Cancel from the payment-choice buttons | The owned request changes from `pending_payment` to `cancelled`; the payment-choice buttons are removed and the payment flow stops. |
| Cancel from the email-entry prompt | The same cancellation is persisted and the email-entry state is cleared before checkout can be initialized. |
| A cancellation callback belongs to a stale or different FSM request | The callback is rejected without changing a delivery request. |
| The request is no longer pending, does not exist, or belongs to another Telegram user | The conditional update affects no rows; paid or otherwise changed requests are not overwritten. |
| Supabase cancellation | One conditional PATCH filters by request ID, customer Telegram ID, and `status=pending_payment`; no read-then-write status race is introduced. |

The database already permits the `cancelled` lifecycle value, so this feature requires no schema migration.

## 6. Error handling and user communication

| Scenario | Expected outcome |
|---|---|
| Invalid location input | User receives a clear message asking them to choose an approved location. |
| Other selected | User receives the owner-contact instruction; no normal request is submitted. |
| Unpriced route | User is told that the fee cannot currently be calculated; no fallback amount is shown. |
| Unexpected Telegram update exception | Technical details and update ID are logged; user receives a generic safe message when a reply-capable message exists. |
| Error response cannot be sent | The secondary failure is logged; no recursive error handling occurs. |
| Logging an exception | BOT_TOKEN and unnecessary customer data are not logged. |
| User-facing error response | Raw exceptions, tracebacks, credentials, file paths, and internal details are not exposed. |
| Any failed operation | The bot does not claim that a delivery request succeeded. |

## 7. Configuration validation

| Scenario | Expected outcome |
|---|---|
| BOT_TOKEN is missing or empty | Settings validation fails without printing the supplied configuration value. |
| LOG_LEVEL is a recognized level | The value is normalized to uppercase. |
| LOG_LEVEL is unknown | Settings validation fails with a safe startup message. |
| OWNER_TELEGRAM_USERNAME is valid | The configured public username is normalized without `@` and used for the owner-contact link. |
| OWNER_TELEGRAM_USERNAME is invalid | Settings validation fails with a safe startup message. |
| Configuration validation fails at startup | The application exits without starting the HTTP webhook server or exposing Pydantic input details. |

## 8. Maintenance checks when the catalogue changes

- Confirm the new location or category with the owner before adding it.
- Update only the central catalogue in src/data/locations/approved_pickup_locations.py.
- Confirm whether the new location has an approved fee before adding pricing data.
- Update the relevant scenarios in this document and the shared-contract documentation.
- Do not create duplicate location lists in handlers, keyboards, or feature modules.

## 9. Delivery Request Repository

| Scenario | Expected outcome |
|---|---|
| Save a valid delivery request | Returns a `SavedDeliveryRequest` containing its UUID primary key and a unique `ARK-XXXX` customer reference. |
| Save multiple requests | Each request receives a distinct UUID and human-readable reference. |
| Save fails due to storage error | DeliveryRequestSaveError is raised; original exception is chained as `__cause__`. |
| Failed save is never reported as success | The repository does not return an ID when persistence fails. |

The production bot composition root uses the Supabase-backed implementation. The in-memory implementation remains only for unit tests and implements the same create/get/update_status contract.

## 10. Automated test execution

- Run `uv run pytest -v` for unit and integration tests.
- Run `uv run ruff check .` for linting.
- Run `MYPYPATH=src uvx --from mypy==1.18.2 mypy --explicit-package-bases --ignore-missing-imports --follow-imports=silent src` for static type checking.
- Run `uv run python -m compileall -q src tests` for application/test compilation.
- Run the checks configured in GitHub Actions on each feature PR.
- Use controlled Telegram smoke testing only when valid development configuration is available. Do not expose BOT_TOKEN in logs or test output.


## 11. Telegram delivery conversation

| Scenario | Expected outcome |
|---|---|
| Start a delivery request | The bot displays every provider-backed pickup choice (currently 15 records). |
| Render pickup choices | Individual halls appear by name; Female hall and Male hall are not shown as locations. |
| Select Other | The owner-contact explanation and a Telegram link button with a prefilled draft are shown; FSM state is cleared. The draft is not sent automatically. |
| Select Chapel as pickup | Ten individual hall destinations are offered; each uses its exact configured price. |
| Select a hall as pickup | The nine other individual hall destinations are offered using the configured category mapping. |
| Select Cafe 1 as pickup | The bot offers Chapel and the nine listed hall destinations at the configured Cafe 1 prices. |
| Select Cafe 2 as pickup | The bot offers Chapel and the nine listed hall destinations at the configured Cafe 2 prices. |
| Select CMSS as pickup | The bot reports that no configured priced route is available; no price is invented. |
| Select an unknown or stale callback | The callback is rejected safely and no request is saved. |
| Select an unpriced route | The bot shows the no-price response and does not proceed to confirmation. |
| Select the same pickup as drop-off | The bot rejects the combination before request preparation or persistence and asks the customer to choose a different destination. |
| Select a valid different drop-off | DeliveryService prepares the request and the exact amount/currency appears in the summary. |
| Change pickup before confirmation | The pickup and destination options are refreshed; the old drop-off is discarded. |
| Change drop-off before confirmation | Destination choices are refreshed for the current pickup. |
| Confirm the request | The latest selections are re-resolved and repriced before repository creation. |
| Confirm a valid request | Repository create is called once and success is shown only after an ID is returned. |
| Repository save fails | A safe failure message is shown; no success response is sent. |
| Reuse a stale confirmation callback | It is rejected and does not create a duplicate request. |
| Review persistence limitations | Documentation identifies the in-memory repository as temporary and non-durable. |

The current priced destination set is derived from DeliveryService outcomes rather than a second hardcoded location catalogue. The test suite must exercise the existing exact Chapel-to-hall prices and the four category-based hall-to-hall prices through the service layer.


## 12. Telegram command menu

| Scenario | Expected outcome |
|---|---|
| Inspect the command registry | Only implemented slash commands are listed, with a non-empty description. |
| Register commands during startup | The bot publishes the centralized command definitions through Telegram's command API before the Telegram webhook is registered. |
| Invoke /start as a customer | The start handler responds with the welcome message, My deliveries and Start a delivery buttons. |
| Select My deliveries | The deliveries:open callback displays the customer's active requests. |
| Select Start a delivery | The existing delivery:start callback begins the delivery conversation. |


## 12. Supabase persistence

| Scenario | Expected outcome |
|---|---|
| Confirm a valid delivery request with Supabase configured | A durable row is inserted and the database-generated UUID is returned. |
| Persist a request | Telegram user ID, optional username, pickup/drop-off IDs and names, exact decimal amount, and NGN currency are stored. |
| Supabase returns a non-success HTTP status | DeliveryRequestSaveError is raised; the bot does not report success. |
| Supabase returns an empty or malformed representation | DeliveryRequestSaveError is raised because no request ID was confirmed. |
| Supabase is unreachable or times out | DeliveryRequestSaveError is raised and the bot does not report success. |
| Bot starts without Supabase URL or service-role key | Startup exits safely before the Telegram webhook is registered. |
| A public/anonymous role accesses operational tables | RLS is enabled and the role has no table privileges. |
| Service-role server accesses operational tables | The backend service role has the required table privileges. |
| Create a payment record in a future payment feature | It must reference a delivery request and use a unique provider reference. |
| Process a provider event in a future webhook feature | Duplicate provider event IDs must be rejected by the unique index. |
| Run the database CI workflow | Local Supabase migrations apply and pgTAP schema/security tests pass; no hosted project is linked or modified. |

The Python repository tests mock the Supabase REST response. The Supabase CI workflow starts an isolated local stack, applies the checked-in migrations, and runs pgTAP assertions. It does not require production credentials.


## 13. Request lifecycle

| Scenario | Expected outcome |
|---|---|
| Construct a new DeliveryRequest | Its initial status is PENDING_PAYMENT. |
| Inspect DeliveryRequestStatus | It defines PENDING_PAYMENT, PAID, ACCEPTED, IN_PROGRESS, AWAITING_CUSTOMER_CONFIRMATION, COMPLETED, and CANCELLED. |
| Persist a request | The database status constraint accepts only the same seven lifecycle values. |
| Mark a request paid | Delivery request status becomes PAID; payment outcome is tracked separately and paid_at is recorded. |
| Accept a paid request | The acceptance timestamp is recorded and the conditional admin transition remains protected by the existing acceptance RPC. |
| Move an accepted request into progress | The request must have both a positive assigned courier Telegram ID and assigned_at timestamp; in_progress_at is recorded separately. |
| Report a delivery | The request moves from IN_PROGRESS to AWAITING_CUSTOMER_CONFIRMATION and delivery_reported_at is recorded. |
| Confirm completion | The request moves from AWAITING_CUSTOMER_CONFIRMATION to COMPLETED and completed_at is recorded. |
| Cancel a pending-payment request | The request moves to CANCELLED and cancelled_at is recorded. |
| Attempt a skipped, stale, or terminal transition | The transition is rejected and the persisted status/timestamps remain unchanged. |
| Repeat a transition after it already succeeded | The current target state is returned without changing the original milestone timestamp. |
| Attempt to start progress without assignment data | The repository rejects it and the database trigger prevents it. |
| Retrieve a persisted request | Pickup and drop-off category values are reconstructed as LocationCategory enum values. |


## 14. Payment domain and repository contracts

| Scenario | Expected outcome |
|---|---|
| Construct a PaymentAttempt | It starts with PaymentStatus.PENDING and does not alter the DeliveryRequestStatus. |
| Inspect PaymentStatus | It defines pending, success, failed, abandoned, reversed, and initialization_failed. |
| Inspect PaymentMethod | It defines card and bank_transfer. |
| Create an attempt with a positive NGN amount and unique provider reference | The repository stores it and returns its identifier. |
| Create another attempt with an existing provider reference | The repository rejects the duplicate. |
| Retrieve an existing attempt by provider reference | The full payment attempt is reconstructed, including method, metadata, and status. |
| Retrieve an unknown provider reference | None is returned. |
| Update an attempt to success | PaymentStatus becomes SUCCESS and paid_at is recorded; delivery status is not changed by the payment repository. |
| Update an unknown provider reference | None is returned. |
| Record a processed provider event for a known reference | The event is linked to the payment, stored as processed, and receives a processed timestamp. |
| Record a processed event without a matching payment | The event can still be stored for audit; its payment link remains null. |
| Record an event with an already-recorded provider event ID | The repository rejects the duplicate. |
| Supabase rejects create/retrieve/update/event operations | The operation-specific PaymentRepositoryError subclass is raised. |
| Run payment repository unit tests | All HTTP behavior is verified with fake sessions; no Paystack credentials or production Supabase access are used. |
| Run GitHub Actions for the feature PR | Lint, compilation, type checks, Python tests, local migration application, and pgTAP tests run in CI. |
| Perform Telegram end-to-end testing | This remains a separate manual smoke test and is not required by the automated CI suite. |


## 15. Paystack hosted checkout and webhook

| Scenario | Expected outcome |
|---|---|
| Confirm a delivery request | The request is saved first with PENDING_PAYMENT. |
| Submit invalid email | The bot requests a valid email and creates no payment attempt. |
| Submit valid email | A distinct PaymentAttempt is saved as PENDING with customer_email and the approved request amount. |
| Initialize Paystack | The request uses NGN, amount in kobo, channels card and bank_transfer, customer email, unique reference, and delivery request metadata. |
| Generate a reference | It is unique and uses only characters accepted by Paystack. |
| Receive the authorization URL | Telegram displays a URL button to the Paystack-hosted checkout page. |
| Paystack initialization fails | The attempt is marked INITIALIZATION_FAILED when possible; the delivery remains PENDING_PAYMENT. |
| Webhook has a missing, invalid, or stale signature | The endpoint returns HTTP 401 and changes no records. |
| Webhook payload is malformed | The endpoint returns HTTP 400. |
| A charge.success event arrives | The backend verifies it with Paystack before changing any payment or delivery status. |
| Verified reference, currency, or amount differs | Processing fails; neither payment nor delivery is marked paid. |
| Verified transaction succeeds | PaymentStatus becomes SUCCESS and paid_at is recorded. |
| Request is still awaiting payment | DeliveryRequestStatus changes from PENDING_PAYMENT to PAID only. It is not accepted or completed automatically. |
| The same webhook is delivered again | The unique event ID prevents duplicate processing and duplicate Telegram confirmation. |
| Event reference is unknown | The event is recorded for audit, with no delivery status update. |
| Unit tests execute | Paystack initialization, amount conversion, signature validation, verification, repository updates, Telegram handoff, and webhook routing use fakes. |
| Actual test checkout executes | This requires Paystack test credentials and a public HTTPS webhook host; it is a manual test and is not run in CI. |

## 16. Paystack operations checklist

- Configure PAYSTACK_SECRET_KEY and PAYSTACK_WEBHOOK_SECRET only as server-side secrets.
- Register the public HTTPS endpoint ending in /webhooks/paystack in the Paystack dashboard.
- Ensure the deployment routes the platform-provided PORT to the aiohttp server.
- Check GET /healthz before testing the webhook.
- Never treat a redirect, checkout URL visit, or customer screenshot as proof of payment. Only the server-side verified transaction changes the persisted payment and delivery statuses.


## 17. Telegram webhook transport

| Scenario | Expected outcome |
|---|---|
| Start without TELEGRAM_WEBHOOK_URL or TELEGRAM_WEBHOOK_SECRET | Startup exits safely; the application does not fall back to polling. |
| Configure an HTTP URL or a URL with the wrong path | Settings validation rejects it; the Telegram endpoint must be public HTTPS and end in /webhooks/telegram. |
| Configure a weak or invalid secret | Settings validation rejects it before startup. |
| Start the application with valid webhook settings | The existing aiohttp server starts, then setWebhook is called with the configured URL, secret, dispatcher update types, and drop_pending_updates=False. |
| Receive an update with the correct Telegram secret header | The request is parsed as an aiogram Update and passed to Dispatcher.feed_update with the existing application dependencies. |
| Receive an update without the secret header or with a wrong secret | The endpoint returns HTTP 401 and does not dispatch the update. |
| Receive malformed JSON or an invalid Update payload | The endpoint returns HTTP 400 and does not dispatch the update. |
| A dispatcher handler fails while processing an update | The endpoint logs the update ID and returns HTTP 500 so Telegram can retry. |
| Inspect the running service | Telegram and Paystack webhooks and /healthz are served by the same aiohttp application and port. |
| Shut down the process normally | The HTTP runner and bot session are closed; the configured Telegram webhook is not deleted. |
| Inspect the bot update transport | Dispatcher.start_polling and getUpdates are not used. |
| Run webhook unit tests | Valid update dispatch, dependency injection, invalid/missing secret, malformed payload, and shared HTTP routes are tested without contacting Telegram. |


## 18. Payment recovery and delivery confirmation idempotency

| Scenario | Expected outcome |
|---|---|
| A customer starts the bot with an unpaid request | `/start` shows a resume button for the latest pending request belonging to that Telegram user. |
| A customer resumes a request | The backend verifies the request ID, Telegram customer ID, and pending-payment status before restoring email entry. |
| A customer tries to resume another user's request | The callback is rejected; no FSM state is restored and no payment attempt is created. |
| A pending request was created before an application restart | The customer can recover it from Supabase without relying on MemoryStorage. |
| Paystack checkout initialization fails | The bot displays a Retry payment button linked to the existing delivery request. |
| Paystack is not configured temporarily | The saved request remains recoverable through the retry button; no new delivery request is created. |
| The customer retries checkout | A new payment attempt and provider reference are created for the same delivery request. |
| The same Telegram confirmation callback is delivered repeatedly | The chat/customer/message idempotency key and unique database index return the same delivery request ID. |
| Two application workers receive the same confirmation | The unique database key allows only one row to be inserted; the other worker reads the existing request ID. |
| An idempotency key is reused for different confirmation details in the in-memory repository | The repository rejects the mismatch rather than associating another delivery with that key. |
| Delivery status changes after request creation | Replaying the original confirmation key still resolves to the original request ID. |
| Delivery persistence fails during confirmation | The handler preserves the confirmation state and does not report success, allowing the same callback to be retried with the same key. |
| Two webhook workers try to claim the same unexpired event lease | The first worker claims it; the next claim excludes it until the lease expires. |
| Run database tests | pgTAP verifies the unique confirmation index, duplicate insert behavior, webhook deduplication, and lease exclusion. |


## 19. Phase 1 customer delivery tracking

| Scenario | Expected outcome |
|---|---|
| Open My deliveries | The bot lists only the caller's active requests and offers History and Start a delivery actions. |
| Customer has no active requests | A helpful empty state is shown with a Start a delivery button. |
| Customer has no completed/cancelled requests | History shows a separate empty state with the normal navigation controls. |
| Customer opens active deliveries | Pending-payment, paid, accepted, in-progress and awaiting-customer-confirmation requests are listed; completed and cancelled requests are excluded. |
| Customer opens history | Only completed and cancelled requests are shown, newest terminal activity first. |
| Customer opens a request detail | Route, reference, amount, payment state, friendly delivery status, next step and milestone timeline are displayed. |
| Customer attempts to open another customer's request UUID | Repository/database ownership filtering returns no record; no details are shown. |
| A customer has multiple active or historical requests | Results are paginated with a bounded page size and stable newest-first ordering. |
| Customer opens a pending-payment request | A Resume payment action is available; the existing payment handler rechecks ownership and pending status. |
| Customer opens an in-progress request | Details show the recorded assignment time and in-progress milestone; no courier Telegram ID is exposed. |
| Customer opens an awaiting-confirmation request | Details explain that receipt confirmation is the next step; Phase 2 implements the confirmation controls. |
| Customer opens a completed or cancelled request | The request is read-only and offers a repeat-request action plus support. |
| Customer repeats a completed/cancelled request | The saved location IDs are re-resolved and the route is repriced using current approved data; the customer must review and confirm the new request. |
| A saved location is no longer approved or priced | Repeat action is rejected with a friendly message; no old price or replacement route is invented. |
| Customer list/detail database query fails | A safe temporary-unavailability response is shown and the technical failure is logged. |
| Inspect Phase 1 assignment fields | The schema stores the numeric courier Telegram ID and assignment time only; courier role, allowlist, dispatch controls, courier messages and reassignment are not enabled until Phase 2. |

The customer list/detail RPCs must filter by both request identifier (when applicable) and the caller's Telegram ID inside the database. Do not retrieve unrestricted request records and filter ownership in the Telegram handler.


## 20. Phase 2 courier dispatch and fulfillment

| Scenario | Expected outcome |
|---|---|
| Courier allowlist is empty | Courier authorization fails closed and the admin dispatch view explains how to configure couriers. |
| Configure duplicate courier IDs with whitespace | Settings normalize the list and expose a unique set of positive numeric IDs. |
| Configure malformed, zero, or negative courier IDs | Settings validation fails before startup. |
| Configured courier sends `/start` | The courier menu opens with assigned deliveries and completed history. |
| Unconfigured user opens a courier callback | The courier router rejects the action. |
| Admin opens accepted dispatch queue | Only accepted requests awaiting assignment are shown with bounded pagination. |
| Admin opens in-progress dispatch queue | In-progress work and requests awaiting customer confirmation are shown. |
| No courier is configured | Assignment is unavailable and the administrator receives a clear configuration message. |
| Admin assigns a configured courier | A conditional database operation records the courier and changes `accepted → in_progress` immediately. |
| Two admins assign the same accepted request concurrently | Only one courier assignment wins; a competing or stale action cannot overwrite it. |
| Assignment callback is repeated | The current assignment is returned and no duplicate operational event or notification is created. |
| Customer receives dispatch notification | The message identifies the human-readable request reference and confirms the delivery is underway. |
| Courier receives assignment notification | The message includes request reference, pickup, drop-off and fee, with a shortcut back to the courier queue. |
| Courier opens active queue or details | Only work assigned to that courier is returned; the projection excludes customer Telegram identity fields. |
| Courier opens completed history | Only completed work previously assigned to that courier is returned. |
| Admin reassigns unfinished work | A reason is required; the expected old courier ID must still match; status remains `in_progress`. |
| Courier is reassigned | The previous courier is notified they no longer own the work; the new courier receives route details and a queue shortcut. |
| Old courier tries to open or report reassigned work | The scoped repository/database returns no request and the action is rejected. |
| Assigned courier reports handoff | The request changes `in_progress → awaiting_customer_confirmation` and records `delivery_reported_at`. |
| Another courier reports the same request | The database rejects the action because the caller is not the assigned courier. |
| Courier repeats the handoff action | Current handoff state is returned without duplicate event or customer notification. |
| Customer receives handoff notification | Confirm receipt and Report a problem buttons are shown. |
| Owning customer confirms receipt | The request changes to `completed`, records `completed_at`, and queues customer, courier and configured-admin notifications. |
| Another customer confirms receipt | The ownership-scoped RPC returns no request and no state changes. |
| Customer repeats receipt confirmation | Current completed state is returned without duplicate event or notifications. |
| Courier reports inability to deliver with a reason | An operational event is recorded, admins are notified, and delivery status remains in progress for manual follow-up. |
| Customer reports a delivery problem with a reason | An operational event is recorded, admins are notified, and the request remains awaiting confirmation. |
| Reason is empty, too short or too long | The handler asks for a valid reason; the repository and RPC reject invalid input. |
| Supabase changes state but Telegram notification delivery fails | The operational transaction remains committed; the existing outbox worker retries the notification. |
| Reassignment/exception/confirmation callback is stale | Conditional database operations reject stale ownership/state; the UI asks the user to refresh. |
| Run Phase 2 pgTAP tests | RLS/grants, courier scoping, transition rules, idempotency, event history and outbox insertion are verified. |
| Production deployment | Apply migration `20270101005000_phase_2_courier_dispatch.sql` to the target Supabase project before deploying the application branch. |


## Phase 3 — Support and operational visibility

### Customer support
1. Open the customer start menu and choose Help. Confirm the support guidance and configured owner contact link are shown.
2. Open an owned delivery awaiting customer confirmation and choose Report a problem. Submit a 3–500 character issue description.
3. Confirm the customer receives an acknowledgment containing a `SUP-XXXXXXXX` reference, the customer problem event and support issue are persisted once, and configured admins are notified through the outbox.
4. Try to report against a delivery owned by another Telegram account. Confirm the repository rejects it and no issue is created.

### Exceptions and resolution
1. Record a courier inability report and a customer delivery problem. Confirm both appear in the paginated admin exceptions queue with request reference, issue type and description.
2. Configure `CUSTOMER_CONFIRMATION_REMINDER_HOURS=1` in a non-production environment and create an undisputed request awaiting customer confirmation with a handoff timestamp older than one hour. Confirm the reminder sweep creates one overdue issue and queues customer/admin outbox notifications.
3. Run the reminder sweep again immediately. Confirm it does not enqueue a duplicate reminder.
4. Create an unresolved customer delivery problem for an awaiting-confirmation request. Confirm the reminder sweep suppresses the customer confirmation reminder while the dispute is open.
5. Resolve an open issue as an authorized admin. Confirm the resolution is auditable, a customer outcome is queued once, the support issue becomes resolved, and delivery/payment statuses do not change.
6. Confirm overdue or disputed requests remain awaiting customer confirmation until the existing customer receipt-confirmation operation changes the lifecycle.

### Admin dashboard
1. Seed requests across paid, accepted, in-progress, awaiting-customer-confirmation and completed statuses. Confirm all five counts are accurate.
2. Open every status page and verify page boundaries, previous/next navigation and refresh behavior.
3. Confirm in-progress rows show assigned courier names when available and the activity section shows recent operations without exposing Telegram numeric IDs.

### Payment recovery
1. Open a pending request and use Resume latest payment. Confirm the existing pending checkout URL is reused rather than creating another attempt.
2. Start two checkout initializations concurrently for one delivery. Confirm the database allows at most one pending payment attempt and the losing caller reuses the existing checkout or receives a safe in-progress response.
3. Click Check payment status while Paystack still reports a pending transaction. Confirm no new checkout is initialized and the customer is advised not to pay again while the provider is processing.
4. Simulate a successful Paystack verification with a delayed webhook. Confirm the status check queues the deterministic reconciliation event and the existing worker processes payment confirmation once.
5. Verify mismatched amount, currency or provider reference is rejected and does not mark the delivery paid.
