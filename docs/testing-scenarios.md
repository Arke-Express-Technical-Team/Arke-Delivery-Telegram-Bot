# Testing Scenarios

This document records the behavior that should be validated as the corresponding features are implemented. It is a test plan, not executable test code.

## Scaffold-stage restriction

The current project stage is a scaffold. Do not add executable test files, test fixtures, or pytest CI execution as part of this stage. CI currently performs linting only. Keep this document updated when requirements or shared contracts change.

## 1. Approved location catalogue

| Scenario | Expected outcome |
|---|---|
| Request all approved locations | Exactly 15 records are returned. |
| Inspect female halls | Deborah, Lydia, Dorcas, and Mary are returned, each classified as FEMALE_HALL. |
| Inspect male halls | Joshua, John, Peter, Daniel, Paul, and Joseph are returned, each classified as MALE_HALL. |
| Inspect other locations | Chapel, Cafe 1 and 2, CMSS, and Other are returned, each classified as OTHER. |
| Retrieve a known location ID | The matching Location record is returned. |
| Retrieve an unknown location ID | None is returned. |
| Check a known location ID | True is returned. |
| Check an unknown location ID | False is returned. |
| Classify a known hall ID | Its correct female or male hall category is returned. |
| Classify a non-hall location | OTHER is returned. |
| Classify an unknown ID | None is returned. |

## 2. Manual-arrangement behavior

| Scenario | Expected outcome |
|---|---|
| Retrieve Other | The location has requires_manual_arrangement=True. |
| Select Other in the delivery flow | The owner-contact instruction is shown and the normal flow stops. |
| Prepare a request with Other as pickup | ManualArrangementRequiredError is raised before pricing is called. |
| Prepare a request with Other as drop-off | ManualArrangementRequiredError is raised before pricing is called. |
| Call PricingService directly with Other | None is returned, even if a matching price mapping is present. |

## 3. Pricing behavior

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

## 4. Delivery and validation behavior

| Scenario | Expected outcome |
|---|---|
| Prepare a request for two normal locations with a configured price | A DeliveryRequest is prepared with the selected locations and exact PricingResult. |
| Prepare a request for an unpriced route | No DeliveryRequest is prepared. |
| Supply an unknown pickup or drop-off ID at the application boundary | Input is rejected with a clear corrective response. |
| Select a hall | The individual hall identity is retained; its category is available to dependent services. |
| Change a selected location before confirmation | The request summary and price reflect the latest valid selection. |

## 5. Error handling and user communication

| Scenario | Expected outcome |
|---|---|
| Invalid location input | User receives a clear message asking them to choose an approved location. |
| Other selected | User receives the owner-contact instruction; no normal request is submitted. |
| Unpriced route | User is told that the fee cannot currently be calculated; no fallback amount is shown. |
| Unexpected application exception | Technical details are logged; the user receives a generic safe message. |
| Logging an exception | No bot token, environment secrets, or unnecessary personal data are included. |
| Any failed operation | The bot does not claim that a delivery request succeeded. |

## 6. Maintenance checks when the catalogue changes

- Confirm the new location or category with the owner before adding it.
- Update only the central catalogue in src/data/locations/approved_pickup_locations.py.
- Confirm whether the new location has an approved fee before adding pricing data.
- Update the relevant scenarios in this document and the shared-contract documentation.
- Do not create duplicate location lists in handlers, keyboards, or feature modules.

## 7. Delivery Request Repository

| Scenario | Expected outcome |
|---|---|
| Save a valid delivery request | Returns a unique string ID (UUID format). |
| Save multiple requests | Each request receives a distinct ID. |
| Save fails due to storage error | `DeliveryRequestSaveError` is raised; original exception is chained as `__cause__`. |
| Failed save is never reported as success | The repository does not return an ID when persistence fails. |

*Retrieval scenarios are excluded pending explicit approval.*
