# Testing Scenarios

This document records the expected behavior for the implemented services and Telegram application. Unit tests should use fake providers and repositories where possible; live Telegram credentials are not required for unit tests.

## 1. Approved location catalogue

| Scenario | Expected outcome |
|---|---|
| Request all approved locations | Exactly 15 records are returned. |
| Inspect female halls | Deborah, Lydia, Dorcas, and Mary are returned, each classified as FEMALE_HALL. |
| Inspect male halls | Joshua, John, Peter, Daniel, Paul, and Joseph are returned, each classified as MALE_HALL. |
| Inspect other locations | Chapel, Cafe 1 and 2, CMSS, and Other are returned, each classified as OTHER. |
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
| Select Other in the delivery flow | The owner-contact instruction is shown and the normal flow stops. |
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
| Cafe 1 and 2 or CMSS used in an unconfigured route | Returns None; no amount is estimated. |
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
| Select Other | Owner-contact instruction is displayed and normal request flow stops. |
| Drop-off catalogue has not been approved | Drop-off selection remains unavailable; pickup or pricing data is not assumed to be an approved destination catalogue. |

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
| Configuration validation fails at startup | The application exits without starting polling or exposing Pydantic input details. |

## 8. Maintenance checks when the catalogue changes

- Confirm the new location or category with the owner before adding it.
- Update only the central catalogue in src/data/locations/approved_pickup_locations.py.
- Confirm whether the new location has an approved fee before adding pricing data.
- Update the relevant scenarios in this document and the shared-contract documentation.
- Do not create duplicate location lists in handlers, keyboards, or feature modules.

## 9. Delivery Request Repository

| Scenario | Expected outcome |
|---|---|
| Save a valid delivery request | Returns a unique string ID (UUID format). |
| Save multiple requests | Each request receives a distinct ID. |
| Save fails due to storage error | DeliveryRequestSaveError is raised; original exception is chained as `__cause__`. |
| Failed save is never reported as success | The repository does not return an ID when persistence fails. |

Retrieval scenarios are excluded pending explicit approval.

## 10. Automated test execution

- Run `uv run pytest -v` for unit and integration tests.
- Run `uv run ruff check .` for linting.
- Run the checks configured in GitHub Actions on each feature PR.
- Use controlled Telegram smoke testing only when valid development configuration is available. Do not expose BOT_TOKEN in logs or test output.


## 11. Telegram pickup conversation

| Scenario | Expected outcome |
|---|---|
| Start a delivery request | The bot sets the pickup-selection state and displays options from LocationProvider. |
| Render pickup options | All 15 provider locations are shown; no second hardcoded catalogue is maintained. |
| Select a hall | The individual hall is retained as the selected pickup; its category remains internal. |
| Select Other | The existing owner-contact message is shown and the conversation state is cleared. |
| Select an unknown or stale callback | The bot rejects it with a safe corrective message and does not treat it as a valid pickup. |
| Select a normal pickup while drop-off approval is pending | The bot confirms the pickup selection but does not continue to pricing or persistence. |

## 12. Drop-off approval gate

The complete drop-off catalogue and selection rules have not yet been approved by the owner. Until that decision is recorded, the bot must not show a drop-off keyboard, accept a drop-off callback, calculate a route price, or save a delivery request. The normal delivery-request flow remains incomplete until approval is available and the approved source is integrated.
