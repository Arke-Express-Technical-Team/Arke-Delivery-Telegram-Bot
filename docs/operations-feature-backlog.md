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

- [x] **01. Define lifecycle transitions.** Added `awaiting_customer_confirmation`, the allowed lifecycle transitions, milestone timestamps, conditional status updates and database enforcement. Normal, stale, invalid and repeated transitions are covered by tests.
- [x] **02. Store courier assignments.** Added nullable courier Telegram ID and assignment timestamp fields, plus delivery-reported time. This is a data foundation only: Phase 1 does not configure couriers, create a courier role, expose courier actions or notify couriers. Assignment history is not needed until reassignment is implemented.
- [x] **03. Add customer active deliveries.** Added a My deliveries entry point with paginated active requests, reference, route, friendly status, payment status and next step. The empty state includes a path to start a new request.
- [x] **04. Add delivery details.** Added ownership-scoped details with route, amount, payment state, milestone timeline and a delivery-specific support link.
- [x] **05. Add delivery history.** Added paginated completed/cancelled history, newest terminal activity first, with detail navigation and a repeat action that revalidates the route using current prices.

**Phase 1 implementation boundary:** The repository stores assignment-related fields, but no courier identity allowlist, courier role, courier menu, dispatch action, assignment workflow or courier notifications are included. Those are Phase 2 work. A courier assignment is intended to mean immediate dispatch; the lifecycle enters `in_progress` when the assignment is made and the courier takes responsibility.

## Phase 2 — Dispatch and courier fulfillment

- [x] **06. Add the courier role.** Configure courier Telegram IDs using the existing role configuration pattern. Provide a courier menu for assigned work.
- [x] **07. Add assignment to admin.** Show available configured couriers on accepted requests, allow selection and record the assignment. Explain when no couriers are configured.
- [x] **08. Notify both parties.** Tell the customer the delivery is underway and send the assigned courier the reference and necessary route details. Provide a way to reopen the assignment.
- [x] **09. Add courier work queue.** List assigned in-progress deliveries and details, with clear next actions. Keep completed work accessible as history.
- [x] **10. Add delivered action.** Courier confirms handoff, moving the request to awaiting_customer_confirmation. Notify the customer with Confirm receipt and Report a problem buttons.
- [x] **11. Add customer confirmation.** On confirmation, mark completed, record the timestamp and notify the customer. Update courier and admin views. Repeated taps should show the current result.
- [x] **12. Handle reassignment and exceptions.** Let admins reassign unfinished work with a reason and notify affected couriers. Let couriers report an inability to deliver for admin follow-up.

### Phase 2 implementation note

Implemented on branch `feat/phase-2-courier-dispatch-fulfillment`. The courier allowlist is configured with `COURIER_TELEGRAM_USER_IDS`; dispatch begins immediately on assignment. Assignment, reassignment, courier/customer reporting, and completion are performed by server-only Supabase RPCs that write an operation event and notification-outbox rows atomically. The new migration is `supabase/migrations/20270101005000_phase_2_courier_dispatch.sql`; it must be applied to the target Supabase environment before deploying this application version. Apply the migration through the approved migration workflow, not from the running bot.

## Phase 3 — Support and operational visibility

- [x] **13. Add customer support.** Added a Help entry point and persisted delivery-specific support references for any active customer-owned delivery. Customer/courier reports create support issues through database RPCs/triggers; customers receive an acknowledgment with the support reference.
- [x] **14. Add an exceptions queue.** Added paginated open customer/courier issues and overdue confirmations. Admins can record a resolution; the customer outcome is queued through the notification outbox. The request lifecycle is not changed by issue resolution or reminders.
- [x] **15. Expand admin dashboard.** Added counts and paginated status views for paid, accepted, in-progress, awaiting-customer-confirmation and completed requests, including assignment and recent activity.
- [ ] **16. Add cancellation and payment resolution.** EXCLUDED from this implementation as requested. No Phase 3 cancellation or refund workflow has been added.
- [x] **17. Improve payment recovery.** Added explicit payment-status checks and clearer retry guidance. A partial unique index and service-side reuse rule prevent multiple pending checkout attempts for one delivery. Verified failed/abandoned attempts are closed through a pending-only RPC, so a delayed check cannot overwrite a webhook-confirmed success.



### Phase 3 implementation note

Implemented on branch `feat/phase-3-support-operational-visibility`. The migration is `supabase/migrations/20270101120000_phase_3_support_and_operations.sql` and must be applied to the target Supabase environment before deploying this application version.

- Reminder default: 24 hours after courier handoff. Configure with `CUSTOMER_CONFIRMATION_REMINDER_HOURS` (valid range: 1–168 hours). Confirm the interval with the operator before production rollout.
- Reminders are deduplicated in the database and use the existing notification outbox. They do not complete requests. An unresolved customer delivery problem suppresses automatic confirmation reminders until staff resolves the issue.
- Support resolution records an operational event and queues the written outcome to the customer. It does not change delivery status or payment status.
- One pending Paystack attempt per delivery is enforced by a partial unique index. The migration deliberately fails with a clear error if historical duplicate pending attempts exist; reconcile them with Paystack before retrying the migration.
- Item 16 remains unchecked and is not part of this branch.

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

- Decision: assigning a courier means dispatch begins immediately; there is no separate courier acceptance step.
- Choose reminder timing and the staff escalation window for unconfirmed deliveries.
- Agree on cancellation and refund handling for each stage.
- Define the business-day cutoff for reporting and whether founder access includes all admin actions by default.

Implement tasks in order where dependencies apply. Each task should include automated tests for its main outcome and relevant empty, repeated or failure cases.
