# Architecture and developer starting point

Read this before implementing an assigned feature. The design separates Telegram presentation, application orchestration, domain models, and persistence so modules can be developed and tested independently.

## Layer responsibilities

- **bot/**: Telegram handlers, keyboards, FSM states, middleware, filters, and user-facing messages. Keep business rules out of handlers.
- **services/**: Location, pricing, and delivery operations. Services must not import aiogram.
- **models/**: Framework-independent shared domain data.
- **repositories/**: Persistence adapters. Services depend on interfaces, not database details.
- **core/**: Configuration and logging.
- **data/**: Central local business data and configuration. Approved pickup options are maintained in src/data/locations/approved_pickup_locations.py.
- **utils/**: Small generic helpers, not business logic.
- **main.py**: Composition root; loads settings, configures logging, registers routers, and starts polling.

## Request flow

Telegram update -> handler -> application service -> domain contract/repository -> result -> handler response. Handlers are adapters, not the source of location or pricing rules.

## Approved pickup locations

src/data/locations/approved_pickup_locations.py is the single source of truth for the pickup options confirmed by the owner. LocationService reads this list by default and exposes it through the shared LocationProvider interface.

The list contains Female Halls, Chapel, Male Halls, Cafe 1 and 2, CMSS, and Other. Other is a special option marked requires_manual_arrangement=True; it is not a normal service location. The Telegram conversation must show the owner-contact instruction and stop the normal delivery flow when it is selected. DeliveryService also rejects manual-arrangement locations before calling the pricing provider.

When an approved pickup location changes, update the central data file and its tests. Do not duplicate the list in keyboards or handlers.

## Scaffold status

Settings, logging, bot startup, router registration, minimal /start handler, domain models, service contracts, location/pricing services, and a unit test baseline are provided. The full conversation, persistence, and production pricing data are not implemented.

## Integration rule

Implement public contracts in shared-contracts.md. Do not import another feature's private implementation. Discuss contract changes in the issue/PR, update the contract and tests, and notify dependent developers.

## Decisions still pending stakeholder confirmation

Approved drop-off locations, pricing model and edge cases, same-location behavior, customer data, request recipient/handoff after a normal request, cancellation, and status updates remain business decisions.
