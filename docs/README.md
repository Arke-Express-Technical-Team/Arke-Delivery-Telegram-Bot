# Documentation Guide

Welcome to the Arke Delivery Telegram Bot documentation.

This folder is the project's technical reference. Use this guide to find the right document for your current task instead of reading every file from beginning to end.

## Start here

If you are new to the project, read the documents in this order:

1. [Project Charter](project-charter.md) — Understand the project goal, scope, deliverables, success criteria, team responsibilities, and decisions that still need stakeholder approval.
2. [Initial Requirements](initial-requirements.md) — Understand the expected user journey, confirmed pickup options, pricing combinations, acceptance criteria, and business rules awaiting confirmation.
3. [Development Workflow](development-workflow.md) — Learn how tasks are assigned through GitHub Issues, how to work on branches and pull requests, and what makes a task complete.
4. [Developer Onboarding](developer-onboarding.md) — Follow the practical checklist before starting your first implementation task.
5. [Architecture](architecture.md) — Understand the codebase layers, central location/pricing data, and module responsibilities.
6. [Shared Contracts](shared-contracts.md) — Review the domain models and service interfaces that feature developers must use when integrating their work.
7. [Testing Scenarios](testing-scenarios.md) — Review the expected behavior and edge cases to validate during implementation.
8. [Stack and Tooling](stack-and-tooling.md) — Learn the tools used by the project and how to install, lint, and run the bot.
9. [Supabase Persistence](supabase-persistence.md) — Set up the local Supabase stack and understand the durable delivery/payment schema.

## Document directory

| Document | What it covers | When to use it |
|---|---|---|
| [Project Charter](project-charter.md) | Project purpose, goals, scope, deliverables, success criteria, stakeholders, risks, and pending decisions. | When you need to understand why we are building the bot or what is in and out of scope. |
| [Initial Requirements](initial-requirements.md) | Customer journey, confirmed pickup choices, pricing combinations, acceptance criteria, and remaining business decisions. | Before implementing user-facing behavior. |
| [Development Workflow](development-workflow.md) | GitHub Issues, feature branches, pull requests, reviews, team communication, and definition of done. | Before picking up a task and when preparing a PR. |
| [Developer Onboarding](developer-onboarding.md) | First-contribution steps, implementation boundaries, PR checklist, and team learning expectations. | Before your first contribution or when checking your work before review. |
| [Architecture](architecture.md) | Module responsibilities, central pickup/pricing data sources, request flow, scaffold status, and integration boundaries. | Before creating or changing modules, handlers, or services. |
| [Shared Contracts](shared-contracts.md) | Domain models, service Protocols, location classification, pricing lookup contract, and contract-change process. | Before implementing a feature that communicates with another module. |
| [Testing Scenarios](testing-scenarios.md) | Documented cases, expected outcomes, and edge cases for location, pricing, delivery, and validation behavior. | When implementing or reviewing behavior that needs validation. |
| [Stack and Tooling](stack-and-tooling.md) | Python, aiogram, uv, pyproject.toml, dependency management, linting, and local setup. | When setting up your environment or choosing how to run project commands. |
| [Implementation Plan](implementation-plan.md) | Project foundation phases, confirmed pickup/pricing data, remaining decisions, and task dependencies. | To understand the original foundation sequence. |
| [Operations Feature Backlog](operations-feature-backlog.md) | Delivery lifecycle, customer tracking, courier dispatch, support, oversight and launch phases with implementation status. | Before starting or reviewing an operational feature phase. |
| [Error Handling and Logging](error-handling-and-logging.md) | Error categories, missing-price behavior, logging levels, privacy rules, handler boundaries, and error scenarios. | When handling invalid input, missing data, or database/API failures. |\n| [Supabase Persistence](supabase-persistence.md) | Local CLI setup, server-side credentials, delivery/payment tables, and migration scope. | When setting up local persistence or changing the database schema. |

## Reading by task

### Before you start an assigned issue

Read the [Project Charter](project-charter.md), [Initial Requirements](initial-requirements.md), [Development Workflow](development-workflow.md), and [Developer Onboarding](developer-onboarding.md). Then read the issue's description and acceptance criteria.

### When implementing a feature

Read [Architecture](architecture.md) to identify the correct module, then [Shared Contracts](shared-contracts.md) to confirm the interface your feature should expose or consume. Refer to [Initial Requirements](initial-requirements.md) for expected behavior.

### When integrating with another developer's work

Use [Shared Contracts](shared-contracts.md) as the integration reference. Do not depend on another feature's private implementation. If a contract needs to change, discuss it in the relevant issue or PR, update the contract and documentation, and notify affected developers before merging.

### When implementing pickup selection

Use LocationProvider.list_locations() to build the Telegram keyboard. Use its category-specific methods where a grouped selection is needed. The provider reads from src/data/locations/approved_pickup_locations.py. When the selected option has requires_manual_arrangement=True, show the owner-contact instruction and stop the normal delivery flow.

### When implementing delivery pricing

Use PricingProvider.calculate(pickup, dropoff). PricingService reads exact route fees and resolves the four confirmed hall-category combinations from src/data/pricing/delivery_prices.py. A missing pair returns None; do not calculate, infer, or invent a fee. Other is never eligible for normal pricing.

### When validating behavior

Use [Testing Scenarios](testing-scenarios.md) as the expected-behavior checklist. The project has executable unit tests and a GitHub Actions CI workflow for linting and tests.

### When setting up or running the project

Follow [Stack and Tooling](stack-and-tooling.md). Follow [Supabase Persistence](supabase-persistence.md) for local database startup and credentials. The root README contains the quick-start commands.

## Important project rule

The pickup options listed in the central location file and the price combinations listed in the central pricing file are confirmed by the owner. Do not duplicate them elsewhere. The currently approved prices include Chapel-to-hall routes, the four hall-to-hall category combinations, and the explicit pickup routes from Cafe 1 and Cafe 2 to their listed destinations. Cafe 1 and Cafe 2 prices are pickup-specific; do not infer reverse routes or fees for unlisted destinations. CMSS remains unpriced, and Other requires manual arrangement. Additional routes, required customer details, and the handoff after a normal request remain pending unless separately confirmed.

Do not invent these details or treat examples and scaffold code as approved production behavior. Raise questions in the relevant GitHub Issue before implementing dependent functionality.

## Keeping documentation useful

- Update the relevant document when requirements, shared interfaces, architecture, setup steps, or behavior change.
- Keep this guide's document directory and reading paths in sync when adding, renaming, or removing documentation.
- Prefer updating an existing document over creating another one that covers the same topic.
- Put technical decisions in the relevant GitHub Issue or PR, then update the documentation when the decision becomes part of the project baseline.
- Use relative links so documentation remains navigable in the repository.
