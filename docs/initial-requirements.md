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

If the user selects **Other** as the pickup location, the bot must stop the normal request flow and ask the user to contact the owner directly through Telegram DM to arrange the pickup. The bot must not treat Other as a normal delivery location or attempt price calculation for it.

## 2. Functional requirements

### FR-01: Start a delivery request

The bot must provide a clear way for a user to begin a delivery request.

**Acceptance criteria**
- The user can start the request through the Telegram bot.
- The bot explains what information is needed next.

### FR-02: Select pickup location

The bot must present the approved pickup options from the central location data source.

**Confirmed pickup options**
- Female Halls
- Chapel
- Male Halls
- Cafe 1 and 2
- CMSS
- Other

**Acceptance criteria**
- The five approved service locations and the Other option are displayed.
- The bot uses the central location data source; handlers must not maintain their own duplicate lists.
- Selecting Other stops the normal delivery flow and displays the owner-contact instruction.
- Other is not passed to pricing or used to create a normal delivery request.
- Invalid pickup IDs are rejected.

### FR-03: Select drop-off location

The bot must allow the user to select or enter a valid drop-off location according to the confirmed drop-off requirements.

**Acceptance criteria**
- The bot retains the user's pickup selection while collecting the drop-off.
- Unsupported or invalid drop-off locations receive clear feedback.

The confirmed pickup list applies to pickup locations. Do not assume it is also the approved drop-off list. The destination names present in the pricing data are route identifiers and do not establish the complete drop-off selection catalogue.

### FR-04: Retrieve delivery cost

The bot must retrieve the delivery cost based on the selected pickup and drop-off locations and the approved pricing data.

**Confirmed price combinations**
- Chapel -> Deborah: ₦800
- Chapel -> Lydia: ₦800
- Chapel -> Mary: ₦800
- Chapel -> Dorcas: ₦850
- Chapel -> John: ₦900
- Chapel -> Peter: ₦900
- Chapel -> Joseph: ₦900
- Chapel -> Joshua: ₦900
- Chapel -> Paul: ₦900
- Chapel -> Daniel: ₦950
- Female Halls -> Female Halls: ₦700
- Male Halls -> Male Halls: ₦800
- Female Halls -> Male Halls: ₦850
- Male Halls -> Female Halls: ₦850

**Acceptance criteria**
- The lookup uses the exact selected pickup and drop-off IDs.
- The returned price matches the configured price for the selected combination.
- A missing or unsupported combination returns no price and is handled with clear feedback.
- The bot must not infer a reverse route, use a default fee, or fabricate a price.
- A location marked as requiring manual arrangement is rejected before price calculation.

### FR-05: Review and confirm request

The bot must show the user a summary before the request is submitted.

**Acceptance criteria**
- The summary includes pickup, drop-off, and retrieved cost.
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
- **Maintainability:** Pickup locations and pricing data should be easy to update without rewriting service logic.
- **Security:** Bot tokens and other secrets must be stored in environment variables or an approved secret store, never committed to the repository.
- **Testability:** Core location validation and price lookup should be covered by automated tests.
- **Documentation:** Developers should be able to install, configure, and run the project from the repository instructions.

## 4. Business rules still requiring confirmation

The following items must not be invented in code:
- Complete approved drop-off locations and whether they follow the same list as pickup.
- Additional routes or pricing exceptions beyond the 14 combinations currently supplied.
- Whether pickup and drop-off may be the same location when that exact pair has no configured fee.
- Required customer details (for example, name, contact, item description, or recipient information).
- Owner Telegram username/link, if the bot should provide a clickable DM button rather than text instructions.
- Delivery request recipient and processing workflow after a normal request is confirmed.
- Request cancellation or editing rules.
- Statuses and status-update responsibilities.

## 5. Initial test scenarios

- Each approved pickup option is returned by the location service.
- Other is marked as requiring manual arrangement.
- Selecting Other produces the owner-contact instruction and does not continue normal request preparation.
- An unknown pickup ID is rejected.
- Each of the 14 confirmed pricing pairs returns its configured fee.
- A location pair with no configured price returns None.
- A manual-arrangement location cannot be priced, even if a matching mapping is injected.
- User changes a selection before confirmation.
- User confirms a request and receives an acknowledgement.
- Unexpected input during each major step.

## 6. Requirement changes

New requirements or changes to approved business rules should be recorded in a GitHub Issue. Update the central data source and relevant documentation when the owner approves a location or pricing change.
