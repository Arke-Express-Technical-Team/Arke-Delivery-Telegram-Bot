# Architecture and developer starting point

Read this before implementing an assigned feature. The design separates Telegram presentation, application orchestration, domain models, and persistence so modules can be developed independently.

## Layer responsibilities

- **bot/**: Telegram handlers, keyboards, FSM states, middleware, filters, and user-facing messages. Keep business rules out of handlers. The centralized error router translates unexpected update failures into safe user responses.
- **services/**: Location, pricing, delivery operations, and reusable application-boundary validation. Services must not import aiogram.
- **models/**: Framework-independent shared domain data.
- **repositories/**: Persistence adapters. Services depend on interfaces, not database details.
- **core/**: Configuration validation and logging.
- **data/**: Central local business data and configuration. Approved pickup options are maintained in src/data/locations/approved_pickup_locations.py; confirmed delivery fees are maintained in src/data/pricing/delivery_prices.py.
- **utils/**: Small generic helpers, not business logic.
- **main.py**: Composition root; loads validated settings, configures logging, registers routers, and starts polling.

## Request flow

Telegram update -> handler -> application service/validation helper -> domain contract/repository -> result -> handler response. Handlers are adapters, not the source of location or pricing rules.

## Application validation and error handling

`services.validation.resolve_location` validates a supplied location ID and resolves it through the existing `LocationProvider`. It raises `InvalidLocationError` for malformed or unknown IDs and deliberately allows provider/infrastructure exceptions to propagate.

Unexpected Telegram update failures are handled by `bot.handlers.errors`. The handler logs the exception and update ID, sends a generic safe response when a reply-capable message exists, and logs a secondary failure if Telegram cannot send that response. Expected business outcomes such as an unconfigured price or manual arrangement must be handled specifically and must not be treated as unexpected exceptions.

Settings validate a non-empty bot token and a recognized log level. Configuration validation errors are not printed because raw validation output may contain supplied secret values.

## Approved pickup locations and hall classification

src/data/locations/approved_pickup_locations.py is the single source of truth for all approved pickup options. It defines 15 individual records:

- Female halls: Deborah, Lydia, Dorcas, Mary.
- Male halls: Joshua, John, Peter, Daniel, Paul, Joseph.
- Other locations: Chapel, Cafe 1 and 2, CMSS, Other.

Each Location has a LocationCategory: FEMALE_HALL, MALE_HALL, or OTHER. The category is part of the shared domain model, not a second list maintained by the service. LocationService reads the central catalogue and exposes methods to list all locations, list each category, retrieve a location, classify a location ID, and check whether an ID exists.

Other is a special option with requires_manual_arrangement=True. It is not a normal service location. The Telegram conversation must show the owner-contact instruction and stop the normal delivery flow when it is selected. DeliveryService rejects manual-arrangement locations before calling the pricing provider.

When an approved pickup location changes, update the central data file and the documented scenarios. Do not duplicate the list in keyboards or handlers.

## Delivery pricing

src/data/pricing/delivery_prices.py is the central source for owner-confirmed fees. Each entry stores a PricingResult using Decimal amounts in NGN.

Chapel-to-hall fees remain keyed by their individual destination IDs. The four confirmed hall-to-hall prices remain keyed by the category pairs female_halls/female_halls, male_halls/male_halls, female_halls/male_halls, and male_halls/female_halls. PricingService maps each selected individual hall to its category price key. This reuses the existing confirmed prices; it does not introduce new amounts or assume individual-hall price differences.

PricingService first checks an exact location-ID pair, then checks the confirmed category pair when both selected locations are halls. It does not calculate distances, infer reverse routes, or apply fallback prices. An unconfigured pair returns None. A location requiring manual arrangement is not eligible for pricing, even if a matching entry is supplied.

No fee is currently configured for Cafe 1 and 2 or CMSS routes, or for any other unlisted pair. Do not treat the pickup list as an approved drop-off catalogue: drop-off selection rules remain a separate business requirement.

When the owner changes a fee, update the central pricing data and the documented scenarios. Keep prices out of service logic, handlers, and keyboards.

## Scaffold status

Settings, logging, bot startup, router registration, minimal /start handler, domain models, service contracts, location/pricing services, centrally maintained confirmed pricing data, reusable location-ID validation, and the centralized Telegram error router are provided. The full conversation and production request workflow are not implemented. Unit tests cover the repository, validation, configuration, and centralized error-handling behavior.

## Integration rule

Implement public contracts in shared-contracts.md. Do not import another feature's private implementation. Discuss contract changes in the issue/PR, update the contract and documentation, and notify dependent developers before merge.

## Decisions still pending stakeholder confirmation

Approved drop-off selection/catalogue and any routes beyond the supplied price list, same-location behavior outside the explicitly priced hall routes, customer data, request recipient/handoff after a normal request, cancellation, and status updates remain business decisions.

## Delivery Request Persistence

The `DeliveryRequestRepository` protocol defines the contract for persisting delivery requests. The application depends only on this interface, not on any specific database technology.

**Current state:** An in-memory implementation (`InMemoryDeliveryRequestRepository`) is provided for development and testing. It stores requests in a local dictionary and generates UUID identifiers.

**Pending decision:** The database technology (PostgreSQL, SQLite, etc.) has not been approved. A persistent implementation must be built only after stakeholder approval.

**Error handling:** Repository implementations raise `DeliveryRequestSaveError` on failure. The application layer catches this to provide safe user feedback without exposing technical details.


## Telegram pickup conversation implementation

The Telegram entry point starts a provider-backed pickup selection. The pickup keyboard is generated from LocationProvider and displays the 15 currently approved pickup locations as individual choices. Hall categories are not exposed as customer-facing choices.

Selecting Other displays OTHER_PICKUP_MESSAGE and ends the normal flow. Selecting another approved pickup currently stops after acknowledging the pickup because the owner has not yet approved the complete drop-off catalogue and its selection rules.

**The normal delivery request flow is therefore not complete.** Until drop-off approval is documented, the bot must not offer drop-off selection, calculate a route price, or save a request. Do not infer the drop-off catalogue from pickup locations or pricing entries.

The application composition root supplies LocationService to Telegram handlers through aiogram dispatcher workflow data. Handlers depend on the LocationProvider protocol, not the concrete service implementation.
