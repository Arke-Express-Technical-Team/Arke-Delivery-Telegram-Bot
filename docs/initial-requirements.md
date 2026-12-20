# Initial Requirements: Arke Delivery Telegram Bot

## Purpose

This document defines the expected behavior of the Arke Delivery Telegram Bot, including the business rules confirmed by the owner.

## 1. Core user journey

1. The user opens the bot in Telegram and starts a delivery request.
2. The bot asks the user to select a pickup location from the approved pickup options.
3. The bot asks the user to select or provide a valid drop-off location according to the agreed drop-off flow.
4. The bot retrieves the delivery fee for the selected pickup/drop-off pair from the approved pricing data.
5. The bot displays a summary of the pickup, drop-off, and fee.
6. The user confirms the request.
7. The bot acknowledges the request and follows the agreed operational handoff.

If the user selects Other as the pickup location, the bot must stop the normal request flow and ask the user to contact the owner directly through Telegram DM to arrange the pickup.

## 2. Functional requirements

### FR-01: Start a delivery request

The bot must provide a clear way for a user to begin a delivery request.

### FR-02: Select pickup location

The bot must present every pickup option returned by the central location data source. The source currently returns 15 records because Cafe 1 and Cafe 2 is represented as one combined option; Cafe 1 and Cafe 2 are separate approved pickup locations and must remain separate selectable choices.

**Pickup options currently represented in the central catalogue (15 records)**

- Female halls: Deborah, Lydia, Dorcas, Mary.
- Male halls: Joshua, John, Peter, Daniel, Paul, Joseph.
- Other: Chapel, Cafe 1 and Cafe 2 (separate selectable locations), CMSS, Other.

**Acceptance criteria**

- Each hall appears as an individual selectable location, not as a generic Female Halls or Male Halls option.
- The bot uses the central location data source; handlers must not maintain duplicate lists.
- Location records expose their classification through the shared Location model.
- Selecting Other stops the normal delivery flow and displays the owner-contact instruction.
- Other is not passed to pricing or used to create a normal delivery request.
- Invalid pickup IDs are rejected.

### FR-03: Select drop-off location

The bot must allow the user to select or enter a valid drop-off location according to the confirmed drop-off requirements.

Drop-off options are derived from the configured route prices through the existing DeliveryService. With the current approved data, Chapel pickup exposes the ten individual halls; an individual hall pickup exposes the ten individual halls through the confirmed hall-category mapping. Cafe 1 and Cafe 2, CMSS, and Other are not offered as normal drop-off choices because no eligible route price is configured. Do not add destinations, reverse routes, or fees that are absent from the central pricing data.

### FR-04: Retrieve delivery cost

The bot must retrieve the delivery cost based on the selected pickup and drop-off locations and approved pricing data.

**Confirmed pricing behavior**

- Chapel to Deborah: ₦800; Lydia: ₦800; Mary: ₦800; Dorcas: ₦850.
- Chapel to John, Peter, Joseph, Joshua, Paul: ₦900 each; Daniel: ₦950.
- Female-hall to female-hall: ₦700.
- Male-hall to male-hall: ₦800.
- Female-hall to male-hall: ₦850.
- Male-hall to female-hall: ₦850.

The hall-to-hall amounts apply by hall category, regardless of which individual halls are selected. These are the existing owner-confirmed group prices, not newly invented per-hall prices.

**Acceptance criteria**

- Pickup and drop-off must be different locations; the same location cannot be selected for both.
- The lookup uses the selected pickup and drop-off locations.
- For hall-to-hall routes, the service resolves the selected halls to their categories and uses the matching confirmed category-pair price.
- The returned price matches the configured amount.
- A missing or unsupported combination returns no price.
- The bot must not infer a reverse route, use a default fee, or fabricate a price.
- A location marked as requiring manual arrangement is rejected before price calculation.

### FR-05: Review and confirm request

The bot must show the selected pickup, drop-off, and exact configured fee before submission. The user must explicitly confirm. The latest selections must be re-resolved and repriced before the existing repository is called. The current repository is in-memory and non-durable. Automatic owner notification and the operational handoff remain pending separate business approval.

### FR-06: Handle errors and unexpected input

The bot must provide useful feedback when a user enters invalid information or an operation cannot be completed. Technical errors must be logged without exposing secrets or sensitive configuration.

## 3. Non-functional requirements

- **Usability:** Prompts and buttons should be clear and easy to follow in Telegram.
- **Reliability:** The core request flow should work consistently for valid inputs.
- **Maintainability:** Pickup locations and pricing data should be easy to update without rewriting service logic.
- **Security:** Bot tokens and other secrets must be stored in environment variables or an approved secret store, never committed to the repository.
- **Documentation:** Developers should be able to install, configure, and run the project from the repository instructions.

## 4. Business rules still requiring confirmation

Do not invent additional pickup records (including splitting Cafe 1 and Cafe 2 without confirmation), additional routes or pricing exceptions, required customer details, owner Telegram username/link, request recipient and handoff, cancellation/editing rules, or request-status responsibilities.

## 5. Test scenarios

Executable unit tests cover the Telegram conversation, service integration, repository behavior, validation, configuration, and error handling. See docs/testing-scenarios.md for the expected behavior checklist and tests.

## 6. Requirement changes

New requirements or changes to approved business rules should be recorded in a GitHub Issue. Update the central data source and relevant documentation when the owner approves a location or pricing change.
