# Initial Requirements: Arke Delivery Telegram Bot

## Purpose

This document defines the initial behavior expected from the first version of the Arke Delivery Telegram Bot. It is based on the confirmed project description and identifies business details that still require stakeholder confirmation.

## 1. Core user journey

1. The user opens the bot in Telegram and starts a delivery request.
2. The bot asks the user to select or provide a pickup location.
3. The bot asks the user to select or provide a drop-off location.
4. The bot calculates the delivery cost using the approved pricing rules.
5. The bot displays a summary of the pickup, drop-off, and cost.
6. The user confirms the request.
7. The bot acknowledges the request and follows the agreed operational handoff.

The exact information collected and the operational handoff in steps 6–7 must be confirmed by the business representative.

## 2. Functional requirements

### FR-01: Start a delivery request
The bot must provide a clear way for a user to begin a delivery request.

**Acceptance criteria**
- The user can start the request through the Telegram bot.
- The bot explains what information is needed next.

### FR-02: Select pickup location
The bot must allow the user to select or enter a valid pickup location from the approved location set.

**Acceptance criteria**
- Valid locations can be selected.
- Unsupported or invalid locations receive clear feedback.
- The approved location list is maintained in a configuration or data source suitable for the implementation.

### FR-03: Select drop-off location
The bot must allow the user to select or enter a valid drop-off location from the approved location set.

**Acceptance criteria**
- Valid locations can be selected.
- The bot retains the user's pickup selection while collecting the drop-off.
- Unsupported or invalid locations receive clear feedback.

### FR-04: Calculate delivery cost
The bot must calculate the delivery cost based on the selected pickup and drop-off locations and the approved pricing rules.

**Acceptance criteria**
- The calculation uses the approved price data.
- The displayed price matches the configured price for the selected combination.
- Missing pricing data is handled safely; the bot must not invent or display an arbitrary price.

### FR-05: Review and confirm request
The bot must show the user a summary before the request is submitted.

**Acceptance criteria**
- The summary includes pickup, drop-off, and calculated cost.
- The user can confirm or return to correct the selection, subject to the final interaction design.
- The bot acknowledges a confirmed request.

### FR-06: Handle errors and unexpected input
The bot must provide useful feedback when a user enters invalid information or an operation cannot be completed.

**Acceptance criteria**
- The bot does not silently fail during the core flow.
- The user receives a clear next step when possible.
- Technical errors are logged without exposing secrets or sensitive configuration.

## 3. Non-functional requirements

- **Usability:** Prompts and buttons should be clear and easy to follow in Telegram.
- **Reliability:** The core request flow should work consistently for valid inputs.
- **Maintainability:** Location and pricing data should be easy to update without rewriting the calculation logic.
- **Security:** Bot tokens and other secrets must be stored in environment variables or an approved secret store, never committed to the repository.
- **Testability:** Core location validation and price calculation should be covered by automated tests.
- **Documentation:** Developers should be able to install, configure, and run the project from the repository instructions.

## 4. Business rules requiring confirmation

Do not finalize implementation assumptions for these items until they are confirmed:

- Full list of supported pickup and drop-off locations.
- Pricing structure: fixed price per location pair, zones, distance-based pricing, or another formula.
- Whether pickup and drop-off may be the same location.
- Whether additional charges or discounts apply.
- Required customer details (for example, name, contact, item description, or recipient information).
- Delivery request recipient and processing workflow.
- Request cancellation or editing rules.
- Statuses and status-update responsibilities.

## 5. Initial test scenarios

- Valid pickup and valid drop-off with a configured price.
- Unsupported pickup location.
- Unsupported drop-off location.
- A location pair with no configured price.
- User changes a selection before confirmation.
- User confirms a request and receives an acknowledgement.
- Unexpected input during each major step.

## 6. Requirement changes

New requirements or changes to approved business rules should be recorded in a GitHub Issue. The issue should describe the reason, expected behavior, and any impact on scope or existing work.
