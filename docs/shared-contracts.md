# Shared contracts and module boundaries

These interfaces are the integration baseline. Discuss changes before dependent modules implement against them.

## Domain models

In models/delivery.py:

- LocationCategory: StrEnum with FEMALE_HALL, MALE_HALL, and OTHER values.
- Location(id: str, name: str, category: LocationCategory = LocationCategory.OTHER, requires_manual_arrangement: bool = False): stable ID, display name, classification, and manual-arrangement flag.
- PricingResult(amount: Decimal, currency: str = "NGN"): money uses Decimal, not float.
- DeliveryRequest(pickup, dropoff, price, customer_telegram_id, customer_telegram_username, status, reference_code, milestone timestamps, assignment fields): prepared/persisted delivery data. The optional `reference_code` is populated by persistence; it is never used as a primary or foreign key. Telegram ID and username are added at confirmation; the username may be absent. Milestone timestamps are populated when their matching lifecycle transition succeeds. Assignment data consists of a nullable courier Telegram ID and assignment timestamp; Phase 1 stores these fields but does not implement courier configuration or assignment actions.
- CustomerDeliveryRequest: customer-safe read model with request reference, route, amount, lifecycle status, latest payment status and lifecycle timestamps. It deliberately excludes Telegram account identifiers and the assigned courier's Telegram ID.
- CustomerDeliveryRequestPage: immutable page of customer-safe request summaries and total count.
- SavedDeliveryRequest(id, reference_code): immutable result of repository creation containing the UUID primary key and customer-facing `ARK-XXXX` reference.
- DeliveryRequestStatus: the persisted delivery lifecycle:
  - PENDING_PAYMENT: request is created and awaits payment.
  - PAID: payment has been confirmed; delivery operations have not yet accepted the request.
  - ACCEPTED: Arke Express has accepted the delivery.
  - IN_PROGRESS: the delivery is being carried out.
  - AWAITING_CUSTOMER_CONFIRMATION: delivery has been reported and the customer must confirm receipt.
  - COMPLETED: delivery work is complete.
  - CANCELLED: the delivery request has been cancelled.
- Allowed delivery transitions are pending_payment → paid or cancelled; paid → accepted; accepted → in_progress; in_progress → awaiting_customer_confirmation; awaiting_customer_confirmation → completed. Completed and cancelled are terminal. Skipped or stale transitions are rejected. Entering in_progress requires an assigned courier ID and assignment timestamp.
- Payment outcomes such as failed, abandoned, or reversed belong to the separate payment status, not DeliveryRequestStatus.
- ManualArrangementRequiredError: raised when a selected location cannot proceed through normal request preparation.

## Approved pickup data

In data/locations/approved_pickup_locations.py:

- APPROVED_PICKUP_LOCATIONS is the single source of truth for all 15 approved pickup options. Cafe 1 and Cafe 2 are separate Location records with distinct IDs (cafe_1 and cafe_2).
- Female halls: Deborah, Lydia, Dorcas, Mary.
- Male halls: Joshua, John, Peter, Daniel, Paul, Joseph.
- Other locations: Chapel, Cafe 1, Cafe 2, CMSS, and Other.
- Every hall is an individual Location record with the corresponding LocationCategory. The non-hall locations use OTHER.
- Other has requires_manual_arrangement=True. It is a conversation handoff, not a location to price or submit.
- LocationService() loads the central catalogue by default. It exposes list_locations(), get_location(), list_female_halls(), list_male_halls(), list_other_locations(), classify_location(), and location_exists().

## Pricing data

In data/pricing/delivery_prices.py:

- DELIVERY_PRICES is the single source of truth for confirmed delivery fees.
- Chapel-to-hall fees are keyed by individual destination IDs.
- Cafe 1 pickup fees are exact pairs: Chapel (900); Deborah, Lydia, Dorcas, and Mary (850); Joshua, Peter, Daniel, Paul, and Joseph (800).
- Cafe 2 pickup fees are exact pairs: Chapel, Deborah, Lydia, Dorcas, Mary, and Joshua (900); Peter, Paul, and Joseph (1,000); Daniel (1,050).
- Cafe 1 and Cafe 2 prices apply only when that cafe is the pickup. No reverse price, John route, or other unlisted route is inferred.
- Hall-to-hall fees remain keyed by the four confirmed category pairs: female_halls -> female_halls (700), male_halls -> male_halls (800), female_halls -> male_halls (850), and male_halls -> female_halls (850).
- PricingService first checks an exact ID pair. If that is absent and both locations are halls, it maps their categories to the existing hall-group pricing keys.
- This category mapping applies the already confirmed group prices to individual halls. It does not create additional price amounts or infer a reverse route.
- Only configured combinations are priced. No default amount or estimate is allowed.

## Service interfaces

In services/contracts.py:

- LocationProvider.list_locations() -> list[Location]
- LocationProvider.get_location(location_id) -> Location | None
- LocationProvider.list_female_halls() -> list[Location]
- LocationProvider.list_male_halls() -> list[Location]
- LocationProvider.list_other_locations() -> list[Location]
- LocationProvider.classify_location(location_id) -> LocationCategory | None
- LocationProvider.location_exists(location_id) -> bool
- PricingProvider.calculate(pickup, dropoff) -> PricingResult | None
- DeliveryRequestRepository.create(request) -> SavedDeliveryRequest
- DeliveryRequestRepository.get(request_id) -> DeliveryRequest | None
- DeliveryRequestRepository.update_status(request_id, status) -> DeliveryRequest | None (compatibility wrapper that applies only an allowed transition)
- DeliveryRequestRepository.transition_status(request_id, expected_status, target_status) -> DeliveryRequest | None (conditional compare-and-set transition)
- DeliveryRequestRepository.list_active_for_customer(customer_telegram_id, limit, offset) -> CustomerDeliveryRequestPage
- DeliveryRequestRepository.list_history_for_customer(customer_telegram_id, limit, offset) -> CustomerDeliveryRequestPage
- DeliveryRequestRepository.get_for_customer(request_id, customer_telegram_id) -> CustomerDeliveryRequest | None

get returns None when the ID does not exist. A lifecycle transition returns the updated request only when the expected current state matches and the target is allowed; otherwise it returns None. Customer list/detail methods always require the numeric Telegram customer ID and enforce ownership in the repository/database query. Active requests exclude completed/cancelled records; history contains only completed/cancelled requests. Both durable and in-memory implementations follow the same protocol. The in-memory implementation is for tests only.

In services/validation.py:

- resolve_location(location_provider, location_id) -> Location resolves a customer-supplied ID through the existing LocationProvider.
- InvalidLocationError is raised for non-string, empty, whitespace-only, or unknown location IDs.
- Provider/infrastructure exceptions are not converted into validation errors and must reach the appropriate error boundary.

PricingProvider.calculate accepts the selected pickup and drop-off Location values. It returns None when the route is not configured or either location requires manual arrangement. DeliveryService.prepare_request raises ManualArrangementRequiredError before calling the pricing provider when either location is marked for manual arrangement.

## Delivery request repository

The repository contract is implemented by:

- InMemoryDeliveryRequestRepository: isolated unit tests only; data is lost on process restart.
- SupabaseDeliveryRequestRepository: production adapter using the server-side Supabase REST API and service-role key.

Supabase stores the Telegram customer ID, optional username, location IDs/names/categories, decimal NGN amount, DeliveryRequestStatus, and a unique `reference_code` matching `ARK-[A-Z0-9]{4}`. A database trigger generates this code and retries a candidate already present under a transaction-scoped advisory lock; a unique index remains the final concurrency guarantee. Existing requests are backfilled before the column becomes non-null. UUIDs remain the primary key and all payment/notification foreign keys continue to point to that UUID. The service-role key must remain a backend secret. RLS is enabled on operational tables and public client roles have no table privileges.

Repository failures use a shared DeliveryRequestRepositoryError base class with operation-specific subclasses: DeliveryRequestSaveError, DeliveryRequestRetrievalError, and DeliveryRequestStatusUpdateError. Storage response details and credentials must not be exposed to Telegram users.

## Phase 2 dispatch and courier models

In `models/delivery.py`:

- `AdminDeliveryRequest` includes the accepted/assignment and fulfilment milestone timestamps plus the assigned courier Telegram ID.
- `AdminDeliveryRequestPage` carries a bounded dispatch page and total count.
- `CourierDeliveryRequest` is a courier-safe projection containing request reference, route, amount, status and relevant milestones. It excludes customer Telegram identity fields.
- `CourierDeliveryRequestPage` carries active work or completed history for one courier.

The repository contract adds:

- `list_admin_dispatch_requests(group, limit, offset)` and `get_admin_dispatch_request(id, group)` for accepted dispatch and in-progress operations. The in-progress group includes requests awaiting customer confirmation.
- `assign_courier(id, admin_id, courier_id, idempotency_key)` for the conditional `accepted → in_progress` dispatch transition.
- `reassign_courier(id, admin_id, expected_courier_id, new_courier_id, reason, idempotency_key)` for a compare-and-set reassignment that requires a reason and keeps the request in progress.
- `list_active_for_courier`, `list_history_for_courier`, and `get_for_courier` for caller-scoped courier work.
- `report_delivery(id, courier_id, idempotency_key)` for `in_progress → awaiting_customer_confirmation`.
- `confirm_delivery(id, customer_id, admin_ids, idempotency_key)` for owner-scoped `awaiting_customer_confirmation → completed`.
- `report_courier_unable_to_deliver` and `report_customer_delivery_problem` for auditable exception reports to configured administrators. These reports do not silently change the delivery status.

The in-memory and Supabase adapters expose the same operations. The Supabase adapter delegates all state changes, event persistence and outbox insertion to transactional RPCs. These RPCs must remain service-role-only. Idempotency keys are supplied per Telegram operation so duplicate callbacks do not repeat transitions or notification insertion.

## Module expectations

- Locations: accepts location IDs/domain values and returns approved Location objects and classifications. No Telegram imports.
- Pricing: accepts two Location values and returns PricingResult or None. Resolves exact pairs or the confirmed hall-category pair. No Telegram handlers, keyboards, FSM, or message objects.
- Delivery request: coordinates preparation/creation through contracts; does not implement pricing rules.
- Telegram conversation: owns prompts, buttons, and state; calls services and renders results. It must check the manual-arrangement flag and show the owner-contact instruction rather than proceeding to drop-off/pricing.
- Validation/error handling: reusable application validation stays independent of aiogram; the Telegram boundary translates expected validation outcomes and delegates unexpected failures to the centralized error router.

## Contract-change procedure

1. Explain why and which modules are affected in the GitHub issue/PR.
2. Propose the smallest compatible change.
3. Update model/interface definitions and this document.
4. Update the documented scenarios in docs/testing-scenarios.md.
5. Notify dependent issue owners before merge.


## Payment domain contracts

The payment domain is separate from the delivery lifecycle and is implemented without Telegram handler dependencies.

In models/delivery.py:

- `DeliveryRequestStatus` is the canonical delivery lifecycle enum. `DeliveryRequestStatus` remains as a backwards-compatible alias for existing consumers.
- `PaymentStatus` describes one payment attempt: PENDING, SUCCESS, FAILED, ABANDONED, REVERSED, and INITIALIZATION_FAILED.
- `PaymentMethod` describes the supported checkout methods: CARD and BANK_TRANSFER.
- `PaymentAttempt` carries the delivery request ID, unique provider reference, decimal amount/currency, selected method, payment status, optional provider transaction ID, checkout URL, provider metadata, and persisted identifiers/timestamps.
- `PaymentEvent` carries the provider event type, payload, optional provider event ID, and an optional payment reference for association. The repository records it with processing status PROCESSED and a processed timestamp.

In services/contracts.py, `PaymentRepository` exposes:

- `create(attempt) -> str`: persists an attempt and returns its database ID.
- `get_by_reference(provider_reference) -> PaymentAttempt | None`: returns the matching attempt or None.
- `update_status(provider_reference, status, ...)`: updates payment state and optional provider transaction, metadata, or checkout fields; returns the updated attempt or None.
- `record_processed_event(event) -> str`: associates the event with a known payment when possible and stores an auditable processed event. Provider event IDs are unique when supplied, so duplicate processing attempts fail rather than silently creating duplicate records.

The contract is implemented by `InMemoryPaymentRepository` for isolated unit tests and `SupabasePaymentRepository` for durable server-side persistence. Both adapters share the same method signatures and not-found behavior. The Supabase adapter uses the existing `payments` and `payment_events` tables created by the persistence foundation; this contract change does not add or apply a production migration.

Payment repository failures use operation-specific exceptions derived from `PaymentRepositoryError`: `PaymentCreationError`, `PaymentRetrievalError`, `PaymentStatusUpdateError`, and `PaymentEventRecordingError`.

A successful payment attempt does not advance a delivery request to ACCEPTED or COMPLETED. Payment status and delivery status must be updated independently by the application workflow after the relevant business decision.


## Paystack integration

Payment creation and provider communication are implemented in the application service layer, not Telegram handlers. PaystackGateway initializes and verifies transactions. PaystackPaymentService coordinates the saved DeliveryRequest, PaymentRepository, and Paystack API.

Checkout is initialized with the persisted request amount, converted from decimal NGN to kobo, the collected customer email, the application's unique reference, currency NGN, channels card and bank_transfer, and metadata containing the delivery request UUID plus its human-readable `ARK-XXXX` reference. The metadata is serialized as a JSON string for the Paystack API. PaymentAttempt now stores customer_email.

The email is collected after the delivery request has been saved. The bot then displays the authorization URL as a Telegram URL button. No card or account details are collected by the bot.

The aiohttp HTTP process exposes GET /healthz and POST /webhooks/paystack. Webhook signatures are checked against the raw request body before parsing. The modern Paystack-Signature header uses the PAYSTACK_WEBHOOK_SECRET signing secret and a 300-second timestamp window. The legacy x-paystack-signature header is supported with PAYSTACK_SECRET_KEY during migration.

A charge.success event is checked against the Paystack verify endpoint. The verified reference, currency, status, and amount in kobo must match the saved PaymentAttempt. The payment is then marked SUCCESS; the delivery request transitions from PENDING_PAYMENT to PAID only. It is not automatically accepted or completed. Event IDs are deterministic hashes of the raw payload, and duplicate events do not send a second Telegram confirmation.


## Telegram webhook transport

- The same aiohttp application hosts GET /healthz, POST /webhooks/telegram, and POST /webhooks/paystack; it does not create a second server.
- TELEGRAM_WEBHOOK_URL is the full public HTTPS URL ending in /webhooks/telegram. TELEGRAM_WEBHOOK_SECRET is a 32–256 character URL-safe secret.
- Startup registers the Telegram webhook with allowed_updates derived from Dispatcher.resolve_used_update_types() and drop_pending_updates=False, preserving queued updates.
- The Telegram endpoint validates X-Telegram-Bot-Api-Secret-Token with constant-time comparison before parsing the request. It validates the JSON as an aiogram Update, then calls Dispatcher.feed_update with the same location, pricing, repository, payment-service, and owner dependencies previously supplied to the polling dispatcher.
- The service does not call Dispatcher.start_polling or Telegram getUpdates. A missing webhook URL or secret prevents startup; there is no silent polling fallback.
- Ordinary application shutdown does not delete the configured Telegram webhook. Telegram can retry updates when the service is temporarily unavailable.
