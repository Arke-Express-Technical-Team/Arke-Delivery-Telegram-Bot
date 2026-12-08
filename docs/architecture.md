# Architecture and developer starting point

Read this before implementing an assigned feature. The design separates Telegram presentation, application orchestration, domain models, and persistence so modules can be developed and tested independently.

## Layer responsibilities
- **bot/**: Telegram handlers, keyboards, FSM states, middleware, and filters. Keep business rules out of handlers.
- **services/**: Location, pricing, and delivery operations. Services must not import aiogram.
- **models/**: Framework-independent shared domain data.
- **repositories/**: Persistence adapters. Services depend on interfaces, not database details.
- **core/**: Configuration and logging.
- **data/**: Local fixtures/configuration only. Approved business data must be confirmed, never invented.
- **utils/**: Small generic helpers, not business logic.
- **main.py**: Composition root; loads settings, configures logging, registers routers, and starts polling.

## Request flow
Telegram update -> handler -> application service -> domain contract/repository -> result -> handler response. Handlers are adapters, not the source of pricing/location rules.

## Scaffold status
Settings, logging, bot startup, router registration, minimal /start handler, domain models, service contracts, sample location/pricing services, and a unit test baseline are provided. The full conversation, persistence, and production business data are not implemented.

## Integration rule
Implement public contracts in shared-contracts.md. Do not import another feature's private implementation. Discuss contract changes in the issue/PR, update the contract and tests, and notify dependent developers.

## Decisions pending stakeholder confirmation
Approved locations, pricing model and edge cases, same-location behavior, customer data, request recipient/handoff, cancellation, and status updates remain business decisions.
