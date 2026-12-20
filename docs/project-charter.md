# Project Charter: Arke Delivery Telegram Bot

## 1. Project overview

**Project name:** Arke Delivery Telegram Bot  
**Project team:** Arke Express Technical Team  
**Project status:** Initiation

The project is to develop a Telegram-based delivery bot that enables users to select pickup and drop-off locations, automatically retrieves the delivery cost for the selected location combination, and supports the delivery process from pickup to drop-off.

## 2. Project goal

Provide a simple and reliable Telegram interface through which a customer can submit delivery location details and receive the applicable delivery cost, while helping the delivery team manage the request.

## 3. Objectives

- Make the pickup and drop-off selection process clear and straightforward.
- Retrieve delivery costs from the owner-approved pricing configuration for supported location combinations.
- Collect the information required to process a delivery request.
- Provide clear confirmation and status information to users.
- Build the bot in a maintainable way that the technical team can validate and extend.

## 4. Scope

### In scope for the initial release

- Telegram bot entry point and user interaction.
- Selection of owner-approved pickup locations.
- Individual selection and classification of the ten approved halls.
- Handling of the Other pickup option through direct owner contact on Telegram.
- Selection or entry of approved drop-off locations once confirmed.
- Delivery fee lookup using the approved pricing data.
- Collection of delivery details required by the business.
- Summary and confirmation of a delivery request.
- Basic handling of invalid input and recoverable errors.
- Documentation, validation scenarios, and setup instructions.

The pickup catalogue is maintained centrally and currently contains 15 records in src/data/locations/approved_pickup_locations.py:

- Female halls: Deborah, Lydia, Dorcas, Mary.
- Male halls: Joshua, John, Peter, Daniel, Paul, Joseph.
- Other options: Chapel, Cafe 1 and Cafe 2 (separate records), CMSS, Other.

Earlier project notes refer to 15 pickup options, but the current catalogue represents Cafe 1 and Cafe 2 as one combined Location record. Confirm whether the cafes should be split into separate customer choices before changing the central catalogue. Each hall is an individual location with a hall category. Other requires manual arrangement with the owner and is not processed as a normal delivery request.

The pricing data is maintained separately in src/data/pricing/delivery_prices.py. It contains the confirmed Chapel-to-named-destination and hall-category combinations. The four hall-to-hall fees continue to apply by category; no additional fee amounts are introduced by splitting the hall catalogue into individual records. A route without a confirmed price must not receive an estimated or default fee. The Telegram flow offers only provider locations for which DeliveryService can prepare a priced request. With the current approved data, Chapel pickup exposes the ten individual halls; an individual hall pickup exposes the ten individual halls through the confirmed category mapping. Cafe 1 and Cafe 2, CMSS, and Other are not offered as normal drop-off choices because no eligible price is configured.

### Out of scope unless approved

- Live GPS tracking or map-based route optimization.
- Online payment processing.
- A separate customer-facing web or mobile application.
- Automated dispatch or driver assignment.
- Advanced analytics and reporting.

Any change to this scope should be discussed and agreed before implementation.

## 5. Expected deliverables

1. A working Telegram delivery bot.
2. A centrally configurable location catalogue and pricing lookup.
3. A delivery request flow covering pickup, drop-off, price display, and request confirmation.
4. Validation of the core user flow and price lookup against documented scenarios.
5. Setup, configuration, and usage documentation.
6. A documented list of known limitations and future improvements.

## 6. Success criteria

The initial release will be considered ready for review when:

- A user can complete the defined delivery request flow in Telegram.
- The bot presents every pickup option from the central data source (currently 15 records); any change to the combined Cafe 1 and Cafe 2 entry requires owner confirmation.
- Individual halls retain their identity and expose the correct female/male classification.
- Selecting Other directs the user to contact the owner and does not continue normal price calculation.
- The bot returns the configured fee for each supported pickup/drop-off combination.
- An unsupported combination does not produce a fabricated price and receives clear feedback.
- The bot clearly displays the selected locations and retrieved cost before confirmation.
- Invalid or unsupported selections are handled with understandable feedback.
- Implemented behavior is validated against the documented scenarios.
- A team member can set up and run the project using the documentation.

## 7. Stakeholders and responsibilities

- **Project stakeholder / business representative:** Confirms business rules, service locations, pricing, and operational requirements.
- **Technical team lead:** Coordinates implementation, clarifies requirements, tracks progress, and reviews delivery against scope.
- **Developers:** Implement assigned tasks, validate their changes, and document relevant decisions.
- **Reviewers:** Review pull requests for correctness, maintainability, and alignment with requirements.

Specific individual assignments will be tracked through GitHub Issues.

## 8. Assumptions and items requiring confirmation

The following must be confirmed by the business representative before the related implementation is finalized:

- Any additional delivery routes, fees, or pricing exceptions beyond the combinations in the current price list.
- Pickup and drop-off must be different locations. The selected pickup is excluded from destination choices even when the pricing service would otherwise return a hall-category fee.
- Required customer and delivery details.
- Owner Telegram username/link if the bot should provide a clickable DM button.
- What happens after a normal request is confirmed (for example, who receives it and how it is processed).
- Whether users may cancel or edit a request.
- Required delivery status updates and who is responsible for updating them.

## 9. Risks and responses

| Risk | Response |
|---|---|
| Additional pricing or route rules are unclear | Confirm and document additional rules before adding routes or fees. |
| A selected route has no configured fee | Return an unavailable result and request clarification; do not estimate a fee. |
| Requirements change during development | Record changes and assess their impact on scope and tasks. |
| Integration or configuration errors | Provide setup instructions and validate the bot in a controlled environment. |
| A task is blocked | Raise the issue early in GitHub Issues and request clarification or assistance. |

## 10. Approval

This charter is a working project baseline. Confirmed pickup options and the currently supplied pricing combinations are recorded above and in their respective central data files. Other business rules and pending decisions should be confirmed by the relevant stakeholder. Changes to objectives or scope should be agreed by the project team and stakeholder before being treated as requirements.
