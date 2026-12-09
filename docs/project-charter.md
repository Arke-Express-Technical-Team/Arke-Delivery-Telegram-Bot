# Project Charter: Arke Delivery Telegram Bot

## 1. Project overview

**Project name:** Arke Delivery Telegram Bot  
**Project team:** Arke Express Technical Team  
**Project status:** Initiation

The project is to develop a Telegram-based delivery bot that enables users to select pickup and drop-off locations, automatically calculates the delivery cost from the selected locations, and supports the delivery process from pickup to drop-off.

## 2. Project goal

Provide a simple and reliable Telegram interface through which a customer can submit delivery location details and receive the applicable delivery cost, while helping the delivery team manage the request.

## 3. Objectives

- Make the pickup and drop-off selection process clear and straightforward.
- Calculate delivery costs using an approved pricing configuration.
- Collect the information required to process a delivery request.
- Provide clear confirmation and status information to users.
- Build the bot in a maintainable way that the technical team can test and extend.

## 4. Scope

### In scope for the initial release

- Telegram bot entry point and user interaction.
- Selection of owner-approved pickup locations.
- Handling of the Other pickup option through direct owner contact on Telegram.
- Selection or entry of approved drop-off locations once confirmed.
- Delivery price calculation based on the approved location pricing rules.
- Collection of delivery details required by the business.
- Summary and confirmation of a delivery request.
- Basic handling of invalid input and recoverable errors.
- Documentation, testing, and setup instructions.

The confirmed pickup options are Female Halls, Chapel, Male Halls, Cafe 1 and 2, CMSS, and Other. The list is maintained centrally in src/data/locations/approved_pickup_locations.py. Other requires manual arrangement with the owner and is not processed as a normal delivery request.

### Out of scope unless approved

- Live GPS tracking or map-based route optimization.
- Online payment processing.
- A separate customer-facing web or mobile application.
- Automated dispatch or driver assignment.
- Advanced analytics and reporting.

Any change to this scope should be discussed and agreed before implementation.

## 5. Expected deliverables

1. A working Telegram delivery bot.
2. A configurable and tested delivery pricing mechanism.
3. A delivery request flow covering pickup, drop-off, price display, and request confirmation.
4. Tests for the core user flow and price calculation.
5. Setup, configuration, and usage documentation.
6. A documented list of known limitations and future improvements.

## 6. Success criteria

The initial release will be considered ready for review when:

- A user can complete the defined delivery request flow in Telegram.
- The bot presents the approved pickup options from the central data source.
- Selecting Other directs the user to contact the owner and does not continue normal price calculation.
- The bot calculates the correct price for the approved pickup/drop-off combinations.
- The bot clearly displays the selected locations and calculated cost before confirmation.
- Invalid or unsupported selections are handled with understandable feedback.
- Core automated tests pass.
- A team member can set up and run the project using the documentation.

## 7. Stakeholders and responsibilities

- **Project stakeholder / business representative:** Confirms business rules, service locations, pricing, and operational requirements.
- **Technical team lead:** Coordinates implementation, clarifies requirements, tracks progress, and reviews delivery against scope.
- **Developers:** Implement assigned tasks, test their changes, and document relevant decisions.
- **Reviewers:** Review pull requests for correctness, maintainability, and alignment with requirements.

Specific individual assignments will be tracked through GitHub Issues.

## 8. Assumptions and items requiring confirmation

The following must be confirmed by the business representative before the related implementation is finalized:

- Approved drop-off locations and whether they use the same list as pickup.
- Pricing table or pricing formula, including any special cases.
- Required customer and delivery details.
- Owner Telegram username/link if the bot should provide a clickable DM button.
- What happens after a normal request is confirmed (for example, who receives it and how it is processed).
- Whether users may cancel or edit a request.
- Required delivery status updates and who is responsible for updating them.

## 9. Risks and responses

| Risk | Response |
|---|---|
| Pricing or drop-off rules are unclear | Confirm and document the rules before implementing price calculation. |
| Requirements change during development | Record changes and assess their impact on scope and tasks. |
| Integration or configuration errors | Provide setup instructions and test the bot in a controlled environment. |
| A task is blocked | Raise the issue early in GitHub Issues and request clarification or assistance. |

## 10. Approval

This charter is a working project baseline. Confirmed pickup options are recorded above and in the central location data file. Other business rules and pending decisions should be confirmed by the relevant stakeholder. Changes to objectives or scope should be agreed by the project team and stakeholder before being treated as requirements.
