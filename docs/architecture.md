# Architecture and developer starting point

Read this before implementing an assigned feature. The design separates Telegram presentation, application orchestration, domain models, and persistence so modules can be developed independently.

## Layer responsibilities

- **bot/**: Telegram handlers, keyboards, FSM states, middleware, filters, command definitions, and user-facing messages. Keep business rules out of handlers. The commands module is the single source of truth for Telegram command names and descriptions; startup registers its command list with Telegram. The centralized error router translates unexpected update failures into safe user responses.
- **services/**: Location, pricing, delivery operations, and reusable application-boundary validation. Services must not import aiogram.
- **models/**: Framework-independent shared domain data.
- **repositories/**: Persistence adapters. Services depend on interfaces, not database details.
- **core/**: Configuration validation and logging.
- **data/**: Central local business data and configuration. Approved pickup options are maintained in src/data/locations/approved_pickup_locations.py; confirmed delivery fees are maintained in src/data/pricing/delivery_prices.py.
- **utils/**: Small generic helpers, not business logic.
- **main.py**: Composition root; loads validated settings, configures logging, registers Telegram commands and routers, starts the shared aiohttp server, and registers the Telegram webhook.

## Request flow

Telegram update -> handler -> application service/validation helper -> domain contract/repository -> result -> handler response. Handlers are adapters, not the source of location or pricing rules.

## Application validation and error handling

`services.validation.resolve_location` validates a supplied location ID and resolves it through the existing `LocationProvider`. It raises `InvalidLocationError` for malformed or unknown IDs and deliberately allows provider/infrastructure exceptions to propagate.

Unexpected Telegram update failures are handled by `bot.handlers.errors`. The handler logs the exception and update ID, sends a generic safe response when a reply-capable message exists, and logs a secondary failure if Telegram cannot send that response. Expected business outcomes such as an unconfigured price or manual arrangement must be handled specifically and must not be treated as unexpected exceptions.

Settings validate a non-empty bot token, a recognized log level, and the owner Telegram username used for manual-arrangement contact links. Configuration validation errors are not printed because raw validation output may contain supplied secret values.

## Approved pickup locations and hall classification

src/data/locations/approved_pickup_locations.py is the single source of truth for the pickup options currently represented in code. It currently defines 15 records:

- Female halls: Deborah, Lydia, Dorcas, Mary.
- Male halls: Joshua, John, Peter, Daniel, Paul, Joseph.
- Other locations: Chapel, Cafe 1 and Cafe 2, CMSS, Other.

**Catalogue clarification:** Cafe 1 and Cafe 2 are two separate approved pickup locations, represented by distinct `Location` records (`cafe_1` and `cafe_2`). LocationService returns 15 records, and the Telegram keyboard mirrors LocationProvider exactly.

Each Location has a LocationCategory: FEMALE_HALL, MALE_HALL, or OTHER. The category is part of the shared domain model, not a second list maintained by the service. LocationService reads the central catalogue and exposes methods to list all locations, list each category, retrieve a location, classify a location ID, and check whether an ID exists.

Other is a special option with requires_manual_arrangement=True. It is not a normal service location. When selected, the Telegram conversation shows an owner-contact instruction and a button that opens the configured owner chat with a prefilled message identifying the Arke Express bot and the selected Other option. The customer must review and send the draft; the bot does not send a message automatically. The owner username is configured through OWNER_TELEGRAM_USERNAME (default: tr_ea_su_re). The normal delivery flow stops. DeliveryService rejects manual-arrangement locations before calling the pricing provider.

When an approved pickup location changes, update the central data file and the documented scenarios. Do not duplicate the list in keyboards or handlers.

## Delivery pricing

src/data/pricing/delivery_prices.py is the central source for owner-confirmed fees. Each entry stores a PricingResult using Decimal amounts in NGN.

Chapel-to-hall fees remain keyed by their individual destination IDs. The four confirmed hall-to-hall prices remain keyed by the category pairs female_halls/female_halls, male_halls/male_halls, female_halls/male_halls, and male_halls/female_halls. PricingService maps each selected individual hall to its category price key. This reuses the existing confirmed prices; it does not introduce new amounts or assume individual-hall price differences.

PricingService first checks an exact location-ID pair, then checks the confirmed category pair when both selected locations are halls. It does not calculate distances, infer reverse routes, or apply fallback prices. An unconfigured pair returns None. A location requiring manual arrangement is not eligible for pricing, even if a matching entry is supplied.

Cafe 1 and Cafe 2 now have confirmed pickup-only prices for explicitly listed destinations: each offers Chapel and nine named halls, with different fees where specified in the central pricing table. Cafe routes are exact ID pairs; no fee is inferred for John, CMSS, another unlisted destination, or a reverse route with a cafe as drop-off. The Telegram conversation derives available drop-off choices by asking DeliveryService to prepare each provider location for the selected pickup and displaying only locations with a configured price. With the current confirmed data, this exposes ten individual halls for a Chapel pickup, nine other halls for an individual hall pickup, and ten destinations for either Cafe pickup. The selected pickup itself is never offered as its own drop-off. Cafe 1 and Cafe 2 are not offered as drop-offs; CMSS remains unpriced, and Other requires manual arrangement.

When the owner changes a fee, update the central pricing data and the documented scenarios. Keep prices out of service logic, handlers, and keyboards.

## Scaffold status

Settings, logging, bot startup, domain models, service contracts, location/pricing services, centrally maintained confirmed pricing data, reusable location-ID validation, and the centralized Telegram error router are implemented. The Telegram conversation coordinates pickup selection, priced drop-off selection, request review, explicit confirmation, and repository creation. The production composition root injects `SupabaseDeliveryRequestRepository`; the in-memory implementation remains available for isolated unit tests.

## Integration rule

Implement public contracts in shared-contracts.md. Do not import another feature's private implementation. Discuss contract changes in the issue/PR, update the contract and documentation, and notify dependent developers before merge.

## Decisions still pending stakeholder confirmation

Routes without a configured price remain unavailable, and pickup and drop-off must always be different locations even where the category pricing fallback would otherwise return a fee. The delivery lifecycle is now enforced as `pending_payment → paid → accepted → in_progress → awaiting_customer_confirmation → completed`, with cancellation allowed only from `pending_payment`. Milestone timestamps are stored separately. The database transition trigger and conditional RPC reject skipped or stale transitions; moving into `in_progress` requires assignment data. Paid-request review, the conditional `paid → accepted` transition, administrator authorization and customer acceptance notifications remain documented in `docs/admin-access.md`.

Customer-facing active deliveries, request details and completed/cancelled history use customer-scoped repository methods. The customer detail projection omits Telegram identity fields and assigned courier IDs. Repeat requests are repriced through the current LocationProvider and DeliveryService data before the customer reviews and confirms a new request.

Phase 1 established the courier assignment columns and lifecycle prerequisites. Phase 2 implements courier configuration, numeric-ID authorization, admin dispatch queues, assignment/reassignment, courier active/history queues, courier delivery reporting, customer receipt confirmation and operational exception reporting. These capabilities are implemented through shared repository contracts and server-side Supabase RPCs. Assignment immediately starts the delivery (`accepted → in_progress`); handoff moves it to `awaiting_customer_confirmation`; customer receipt confirmation moves it to `completed`. Reassignment keeps the request in progress and requires the previously assigned courier ID to match. Automatic owner notification or request handoff after initial request creation remains out of scope.

## Delivery Request Persistence

The `DeliveryRequestRepository` protocol defines the contract for persisting delivery requests. The application depends only on this interface, not on any specific database technology.

**Current state:** `SupabaseDeliveryRequestRepository` writes confirmed requests through the Supabase REST API. The app stores the Telegram customer ID, optional username, pickup/drop-off identities, exact decimal NGN amount, and a database-generated UUID. `InMemoryDeliveryRequestRepository` remains available for unit tests.

The schema is versioned under `supabase/migrations/`. It includes `delivery_requests`, `payments`, `payment_events` and the notification outbox. DeliveryRequest has a RequestStatus lifecycle of pending_payment, paid, accepted, in_progress, awaiting_customer_confirmation, completed and cancelled. Payment outcomes remain in the separate payment status. The repository contract supports creation, customer/admin retrieval, owner-scoped active/history queries and conditional lifecycle transitions. The Supabase adapter reconstructs saved location categories and milestone timestamps. Paystack initialization, callbacks and webhook processing are already part of the current application.

The bot requires `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` at startup. The service-role key is server-only. RLS is enabled on all operational tables and access is revoked from `anon` and `authenticated`; the bot server accesses them with the service-role key. Local development uses the Supabase CLI stack. Production migrations are not applied automatically by this repository change.

**Error handling:** Repository implementations raise `DeliveryRequestSaveError` on failure. The application layer catches this to provide safe user feedback without exposing technical details.


## Telegram delivery conversation

The conversation uses the existing LocationProvider, DeliveryService, and DeliveryRequestRepository through dependency injection. It does not maintain location or price data.

1. The customer selects a pickup from all 15 provider records, including separate Cafe 1 and Cafe 2 options. Individual halls are shown by name; hall categories remain internal.
2. Selecting Other displays the owner-contact instruction and a Telegram button to the configured owner. The link pre-fills a message identifying the bot and the Other pickup choice; the customer reviews and sends the message manually. The normal flow ends.
3. For a normal pickup, the handler asks DeliveryService to prepare a request for each provider location and displays only destinations with a configured price. This uses the existing pricing service and does not create a second drop-off catalogue.
4. The customer selects a different drop-off location. The handler rejects pickup-equals-drop-off selections, prepares the selected route through DeliveryService, and displays the exact amount and currency in a review summary.
5. The customer can change pickup or drop-off before confirmation. The summary and price are recalculated from the latest selections.
6. Only the explicit confirmation callback invokes DeliveryRequestRepository.create. A success response is sent only after a request ID is returned. DeliveryRequestSaveError produces a safe failure response and is logged.

The delivery lifecycle is pending_payment → paid → accepted → in_progress → completed, with cancelled as a terminal cancellation state. Payment failures/reversals are represented on the payment record rather than as delivery statuses. RequestStatus is defined in the domain model and constrained to the same values in the database.\n\nThe currently configured prices expose Chapel-to-individual-hall routes, the explicitly listed Cafe 1 and Cafe 2 pickup routes, and hall-to-hall routes using the four confirmed hall-category prices. Cafe routes are exact and pickup-specific; Cafe-to-John, CMSS routes, unlisted routes, and routes with Cafe 1 or Cafe 2 as drop-off remain unpriced.

The repository injected by the composition root is SupabaseDeliveryRequestRepository. It writes to the configured Supabase project and returns the database-generated request UUID. This flow does not automatically notify the owner.

## Telegram and Paystack webhook hosting

The application runs one aiohttp server for three endpoints: GET /healthz, POST /webhooks/telegram, and POST /webhooks/paystack. Telegram is webhook-only; no long-polling worker runs alongside it. Startup registers the public Telegram URL, a secret token, and only the update types used by the configured dispatcher. Incoming Telegram requests are checked against X-Telegram-Bot-Api-Secret-Token before an aiogram Update is passed to Dispatcher.feed_update. Existing service and repository dependencies are passed to the dispatcher for normal handler injection.


## Customer delivery tracking

The `customer_deliveries` router handles the My deliveries entry point, paginated active requests and history, ownership-checked request details, support links and repeat-request preparation. It calls only the shared `DeliveryRequestRepository`, `LocationProvider` and `DeliveryService` contracts. The repository enforces Telegram customer ownership and returns a customer-safe projection; handlers do not query Supabase directly.

The customer detail view uses the persisted lifecycle and payment status with individual milestone timestamps. A repeat action resolves the saved location IDs against the current approved catalogue and recalculates the price through DeliveryService; it does not clone an old price or directly create another request.


## Phase 2 dispatch and courier fulfillment

The courier role uses `COURIER_TELEGRAM_USER_IDS`, matching the existing numeric admin allowlist convention. `CourierFilter` authorizes the courier router by Telegram numeric ID. The composition root injects both role allowlists; no role names or permissions are inferred from Telegram usernames.

The `admin_dispatch`, `courier`, and `customer_delivery_actions` routers own the admin dispatch UI, courier work queue, and customer handoff actions respectively. Message content is configured in `bot/messages.json`; reusable keyboard construction stays in `bot/keyboards`. FSM state is used only to collect reassignment and exception reasons; database state is authoritative.

The `DeliveryRequestRepository` contract exposes admin dispatch pages, courier-safe pages/details, assignment, reassignment, delivery reporting, customer confirmation and exception reporting. Both in-memory and Supabase adapters implement the contract. Production operations use security-definer RPCs restricted to `service_role`; ownership/assignment checks occur in PostgreSQL, not only in Telegram handlers. Courier projections deliberately omit customer Telegram identifiers.

Migration `20270101005000_phase_2_courier_dispatch.sql` adds `delivery_operation_events`, event-linked notification payloads, dispatch indexes and transactional RPCs. Each lifecycle action writes its event and notification-outbox rows in the same transaction. Telegram messages are sent by the existing `PaystackWebhookWorker` outbox loop, which retains the existing lease/retry semantics. Courier and customer issue reports are recorded for admin follow-up; resolution and escalation are Phase 3.


## Phase 3 support and operational visibility

The `support` router provides a Help entry point. Delivery-specific issue reporting remains on the customer-owned delivery detail and handoff flow. Existing Phase 2 customer/courier problem events are converted into durable `delivery_support_issues` by a database trigger, so the operation event and support issue are committed together. Customers can retrieve only the reference associated with their own request and report idempotency key.

The `admin_operations` router owns the Phase 3 status dashboard and exceptions queue. It depends on `OperationsRepository`; it does not query Supabase directly. Status counts, paginated request projections, recent events, open issue pages, issue details and resolution all use restricted service-role RPCs. The delivery assignment and lifecycle state remain owned by the Phase 2 delivery repository and RPCs.

Admin issue resolution inserts an operational event, updates only the support issue, and enqueues the customer outcome in `payment_notification_outbox` within one database transaction. A resolution does not alter delivery or payment status. Overdue customer confirmations are generated by a small periodic task in the composition root. The database tracks the last reminder time, suppresses reminders while any support issue for the delivery remains open, creates an overdue support issue, and enqueues customer/admin notifications. No reminder path marks a request completed.

Payment recovery uses the persisted `PaymentAttempt` records. A status check verifies an existing Paystack reference and enqueues a deterministic reconciliation event; it never initializes a new checkout. Checkout initialization reuses an existing pending authorization URL, and the database's partial unique index prevents concurrent pending attempts for one delivery. A migration preflight refuses to install the index while legacy duplicate pending attempts remain, because they must first be reconciled with Paystack. When Paystack verification confirms an attempt is failed or abandoned, a service-role-only RPC locks the payment row and updates it only while its status is still pending. A delayed status check therefore cannot overwrite a success already recorded by a webhook.

The reminder interval defaults to 24 hours and is configurable through `CUSTOMER_CONFIRMATION_REMINDER_HOURS` (1–168). Confirm this operating interval before production deployment.
