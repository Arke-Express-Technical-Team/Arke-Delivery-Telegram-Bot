# Delivery operations feature backlog

## Goal

Launch a reliable Telegram delivery service where customers can request, pay for, track and confirm deliveries, and the team can review, assign and fulfill them with minimal manual coordination.

## Starting point

The repository already contains location selection, approved pricing, request confirmation, Paystack checkout and payment processing, a paid-request admin dashboard, admin acceptance and customer acceptance notifications. The existing status enum includes pending_payment, paid, accepted, in_progress, completed and cancelled. The following tasks cover the remaining operational workflow.

## Proposed lifecycle

| Status | Meaning | Next step |
| --- | --- | --- |
| pending_payment | Request saved, payment outstanding | Payment succeeds |
| paid | Payment verified, awaiting admin review | Admin accepts |
| accepted | Admin accepted, awaiting courier assignment | Admin assigns courier |
| in_progress | Assigned courier is handling the delivery | Courier reports delivery |
| awaiting_customer_confirmation | Courier reports delivery, customer confirmation outstanding | Customer confirms or reports a problem |
| completed | Customer confirmed receipt | Terminal normal outcome |
| cancelled | Request cancelled through an appropriate resolution process | Record reason and handle any payment separately |

Use awaiting_customer_confirmation as the proposed new status name. Assignment starts in_progress when the courier is actually taking responsibility. Keep assignment and milestone timestamps as separate data. Never mark a delivery completed solely because time passed.

## Phase 1 — Delivery records and customer tracking

- [ ] **01. Define lifecycle transitions.** Add the confirmation-pending status, document allowed transitions and record milestone timestamps. Test normal and repeated actions.
- [ ] **02. Store courier assignments.** Record courier Telegram ID, assignment time and delivery-reported time. Preserve assignment history if reassignment is supported.
- [ ] **03. Add customer active deliveries.** Provide a My deliveries entry point with reference, route, status and next action. Show a helpful empty state and a way to start a request.
- [ ] **04. Add delivery details.** Show route, amount, payment state, timeline and relevant support action. Show friendly status labels and only the customer's own requests.
- [ ] **05. Add delivery history.** Paginate completed and cancelled requests, newest first. Allow opening details and starting a similar request using current prices.

## Phase 2 — Dispatch and courier fulfillment

- [ ] **06. Add the courier role.** Configure courier Telegram IDs using the existing role configuration pattern. Provide a courier menu for assigned work.
- [ ] **07. Add assignment to admin.** Show available configured couriers on accepted requests, allow selection and record the assignment. Explain when no couriers are configured.
- [ ] **08. Notify both parties.** Tell the customer the delivery is underway and send the assigned courier the reference and necessary route details. Provide a way to reopen the assignment.
- [ ] **09. Add courier work queue.** List assigned in-progress deliveries and details, with clear next actions. Keep completed work accessible as history.
- [ ] **10. Add delivered action.** Courier confirms handoff, moving the request to awaiting_customer_confirmation. Notify the customer with Confirm receipt and Report a problem buttons.
- [ ] **11. Add customer confirmation.** On confirmation, mark completed, record the timestamp and notify the customer. Update courier and admin views. Repeated taps should show the current result.
- [ ] **12. Handle reassignment and exceptions.** Let admins reassign unfinished work with a reason and notify affected couriers. Let couriers report an inability to deliver for admin follow-up.

## Phase 3 — Support and operational visibility

- [ ] **13. Add customer support.** Provide a Help action and a delivery-specific problem report. Save the reference and issue for admin follow-up and acknowledge receipt.
- [ ] **14. Add an exceptions queue.** Surface delivery problems and overdue customer confirmations. Let admins record a resolution and communicate the outcome. Decide the reminder interval with the operator; do not silently complete disputed deliveries.
- [ ] **15. Expand admin dashboard.** Add counts and paginated lists for paid, accepted, in-progress, awaiting confirmation and completed requests. Show assignment and recent activity.
- [ ] **16. Add cancellation and payment resolution.** Define who can cancel at each stage, capture reasons and track any refund decision separately. Start with manual refund coordination if that is the operating policy.
- [ ] **17. Improve payment recovery.** Make unpaid requests and retry options understandable. Show payment confirmation delays and a support path without creating duplicate charges.

## Phase 4 — Founder oversight

- [ ] **18. Add the founder role.** Configure founder Telegram IDs and provide access to operational dashboards and admin functions. Define which management actions founders can perform.
- [ ] **19. Add daily overview.** Show requests created today, paid today, completed today and outstanding by status. Use Africa/Lagos dates and label the metric definitions.
- [ ] **20. Add historical reporting.** Provide date-range counts and collected payment totals, distinguishing payments from completed deliveries and refunds.
- [ ] **21. Add team management visibility.** Show configured admins and couriers, active assignments and workload. Decide whether changing role membership remains an environment-only operation.
- [ ] **22. Add activity history.** Show who accepted, assigned, reported delivery or resolved an exception, with timestamps and reasons where relevant.

## Phase 5 — Launch experience and checks

- [ ] **23. Polish navigation.** Provide consistent Home, Back, Cancel and Help actions where appropriate. Keep status text readable and avoid exposing internal identifiers.
- [ ] **24. Handle interruptions.** Recover from old buttons, restarted conversations and temporarily failed notifications. Provide a way to reopen current delivery details.
- [ ] **25. Run end-to-end scenarios.** Test payment through completion, multiple requests, no available courier, reassignment, missing confirmation, dispute and cancellation. Test Telegram interactions in a staging bot.
- [ ] **26. Prepare operations.** Write a short daily checklist for reviewing paid requests, dispatching work, handling exceptions and reconciling payments. Run a small supervised pilot before launch.

## Customer experience acceptance criteria

- Customers can find a request without remembering its reference.
- Every status explains what is happening and what the customer should do next.
- Notifications arrive at acceptance, dispatch, reported delivery and completion without unnecessary repetition.
- Customers can report a problem instead of confirming a delivery they did not receive.
- A delayed confirmation remains visible to staff and can receive a courteous reminder.

## Decisions to make during implementation

- Confirm whether assignment means immediate dispatch or whether a separate courier acceptance step is needed.-Answer courier assignment means immediate dispatch
- Choose reminder timing and the staff escalation window for unconfirmed deliveries.
- Agree on cancellation and refund handling for each stage.
- Define the business-day cutoff for reporting and whether founder access includes all admin actions by default.

Implement tasks in order where dependencies apply. Each task should include automated tests for its main outcome and relevant empty, repeated or failure cases.
