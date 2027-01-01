begin;

select no_plan();

select has_table('public', 'delivery_support_issues', 'support issues are persisted separately from delivery status');
select has_column('public', 'delivery_support_issues', 'reference_code', 'support issues have customer-facing references');
select has_column('public', 'delivery_requests', 'last_customer_confirmation_reminder_at', 'confirmation reminders have a deduplication timestamp');
select has_function('public', 'get_customer_support_issue_reference', array['uuid', 'bigint', 'text'], 'customers can retrieve their issue reference by owned request and idempotency key');
select has_function('public', 'create_customer_delivery_support_issue', array['uuid', 'bigint', 'text', 'bigint[]', 'text'], 'customers can report a problem against an active owned delivery');
select has_function('public', 'list_admin_delivery_exceptions', array['integer', 'integer'], 'admins can page through open exceptions');
select has_function('public', 'resolve_delivery_support_issue', array['uuid', 'bigint', 'text', 'text'], 'admins can resolve issues atomically');
select has_function('public', 'enqueue_customer_confirmation_reminders', array['integer', 'bigint[]'], 'reminders are queued through the outbox');
select has_function('public', 'get_admin_operations_dashboard', array['text', 'integer', 'integer'], 'admin counts and request pages are available');
select has_function('public', 'mark_pending_payment_attempt_terminal', array['text', 'text'], 'terminal payment statuses are applied conditionally while an attempt is pending');
select ok(
    has_function_privilege('service_role', 'public.resolve_delivery_support_issue(uuid,bigint,text,text)', 'EXECUTE'),
    'service role can resolve support issues'
);
select ok(
    has_function_privilege('service_role', 'public.mark_pending_payment_attempt_terminal(text,text)', 'EXECUTE'),
    'service role can close a pending payment attempt'
);
select ok(
    not has_function_privilege('anon', 'public.mark_pending_payment_attempt_terminal(text,text)', 'EXECUTE'),
    'anonymous clients cannot close payment attempts'
);
select ok(
    not has_function_privilege('anon', 'public.resolve_delivery_support_issue(uuid,bigint,text,text)', 'EXECUTE'),
    'anonymous clients cannot resolve support issues'
);
select ok(
    (select relrowsecurity from pg_class where oid = 'public.delivery_support_issues'::regclass),
    'support issue table has row level security enabled'
);
select ok(
    exists (
        select 1 from pg_indexes
        where schemaname = 'public'
          and indexname = 'payments_one_pending_attempt_per_delivery_idx'
    ),
    'only one pending payment attempt is allowed per delivery'
);

insert into public.delivery_requests (
    id, customer_telegram_id, customer_telegram_username,
    pickup_location_id, pickup_location_name, pickup_location_category,
    dropoff_location_id, dropoff_location_name, dropoff_location_category,
    amount, currency, status, reference_code,
    assigned_courier_telegram_id, assigned_at, in_progress_at, delivery_reported_at
) values
(
    'd6100000-0000-4000-8000-000000000061', 776061, 'phase3_customer',
    'chapel', 'Chapel', 'other', 'deborah', 'Deborah', 'female_hall',
    850.00, 'NGN', 'awaiting_customer_confirmation', 'ARK-P361',
    886061, now() - interval '3 hours', now() - interval '3 hours', now() - interval '2 hours'
),
(
    'd6200000-0000-4000-8000-000000000062', 776062, 'phase3_customer_two',
    'peter', 'Peter', 'male_hall', 'lydia', 'Lydia', 'female_hall',
    900.00, 'NGN', 'awaiting_customer_confirmation', 'ARK-P362',
    886062, now() - interval '3 hours', now() - interval '3 hours', now() - interval '2 hours'
),
(
    'd6300000-0000-4000-8000-000000000063', 776063, 'phase3_customer_three',
    'joshua', 'Joshua', 'male_hall', 'mary', 'Mary', 'female_hall',
    950.00, 'NGN', 'in_progress', 'ARK-P363',
    886063, now() - interval '2 hours', now() - interval '2 hours', null
);

insert into public.payments (
    delivery_request_id, provider_reference, amount, currency, status
) values
(
    'd6300000-0000-4000-8000-000000000063',
    'phase3-pending-payment-63', 950.00, 'NGN', 'pending'
),
(
    'd6200000-0000-4000-8000-000000000062',
    'phase3-successful-payment-62', 900.00, 'NGN', 'success'
);

select is(
    public.mark_pending_payment_attempt_terminal(
        'phase3-pending-payment-63', 'failed'
    )->>'status',
    'failed',
    'verified failed attempts are conditionally closed'
);

select is(
    public.mark_pending_payment_attempt_terminal(
        'phase3-pending-payment-63', 'abandoned'
    ),
    null,
    'a terminal payment cannot be transitioned a second time'
);

select is(
    public.mark_pending_payment_attempt_terminal(
        'phase3-successful-payment-62', 'failed'
    ),
    null,
    'a delayed failure check cannot overwrite a successful payment'
);

select is(
    (
        select status from public.payments
        where provider_reference = 'phase3-successful-payment-62'
    ),
    'success',
    'successful payment remains successful after a stale failure check'
);

insert into public.delivery_operation_events (
    delivery_request_id, event_type, actor_role, actor_telegram_id,
    reason, idempotency_key
) values (
    'd6100000-0000-4000-8000-000000000061',
    'customer_delivery_problem', 'customer', 776061,
    'Customer says the item was not received.',
    'phase3:customer-problem:61'
);

select is(
    (
        select issue.status
        from public.delivery_support_issues issue
        where issue.source_event_id = (
            select event.id from public.delivery_operation_events event
            where event.idempotency_key = 'phase3:customer-problem:61'
        )
    ),
    'open',
    'customer delivery problems create an open support issue'
);

select is(
    public.get_customer_support_issue_reference(
        'd6100000-0000-4000-8000-000000000061',
        776061,
        'phase3:customer-problem:61'
    )->>'reference_code',
    (
        select reference_code
        from public.delivery_support_issues
        where delivery_request_id = 'd6100000-0000-4000-8000-000000000061'
    ),
    'only the owning customer receives the generated support reference'
);

select ok(
    public.create_customer_delivery_support_issue(
        'd6300000-0000-4000-8000-000000000063',
        776063,
        'Courier has not arrived at the agreed pickup location.',
        array[990061]::bigint[],
        'phase3:customer-support:63'
    ) is not null,
    'a customer can report an issue for an active delivery before handoff'
);

select is(
    (
        select issue.issue_type
        from public.delivery_support_issues issue
        join public.delivery_requests request on request.id = issue.delivery_request_id
        where request.id = 'd6300000-0000-4000-8000-000000000063'
    ),
    'customer_support_request',
    'active delivery support reports are persisted with their own issue type'
);

select ok(
    exists (
        select 1
        from public.payment_notification_outbox outbox
        where outbox.delivery_request_id = 'd6300000-0000-4000-8000-000000000063'
          and outbox.notification_type = 'customer_support_issue_admin'
    ),
    'active delivery support reports notify administrators through the outbox'
);

select ok(
    public.create_customer_delivery_support_issue(
        'd6300000-0000-4000-8000-000000000063',
        776064,
        'A different customer must not be able to report on this request.',
        array[990061]::bigint[],
        'phase3:customer-support:wrong-owner'
    ) is null,
    'support report RPC enforces customer request ownership'
);

select is(
    (select status from public.delivery_requests
     where id = 'd6300000-0000-4000-8000-000000000063'),
    'in_progress',
    'reporting a support issue does not change delivery status'
);

select is(
    public.report_delivery_to_customer(
        'd6300000-0000-4000-8000-000000000063',
        886063,
        'phase3:handoff:63'
    )->>'status',
    'awaiting_customer_confirmation',
    'the open support request remains attached after the courier reports handoff'
);



select ok(
    public.resolve_delivery_support_issue(
        (
            select id from public.delivery_support_issues
            where delivery_request_id = 'd6100000-0000-4000-8000-000000000061'
        ),
        990061,
        'Operations contacted the customer and confirmed the next steps.',
        'phase3:resolve:61'
    ),
    'an administrator can record an issue resolution'
);

select is(
    (
        select status from public.delivery_support_issues
        where delivery_request_id = 'd6100000-0000-4000-8000-000000000061'
    ),
    'resolved',
    'resolution changes only support issue state'
);

select ok(
    exists (
        select 1
        from public.payment_notification_outbox outbox
        where outbox.delivery_request_id = 'd6100000-0000-4000-8000-000000000061'
          and outbox.notification_type = 'support_issue_resolved_customer'
    ),
    'resolving an issue queues the customer outcome in the notification outbox'
);

select is(
    (select status from public.delivery_requests
     where id = 'd6100000-0000-4000-8000-000000000061'),
    'awaiting_customer_confirmation',
    'resolving a dispute does not silently complete the delivery'
);

select is(
    public.enqueue_customer_confirmation_reminders(1, array[990061]::bigint[]),
    2,
    'overdue confirmations with no open support issue receive a reminder'
);

select is(
    public.enqueue_customer_confirmation_reminders(1, array[990061]::bigint[]),
    0,
    'a second reminder sweep does not enqueue duplicates within the interval'
);

select is(
    (select status from public.delivery_requests
     where id = 'd6200000-0000-4000-8000-000000000062'),
    'awaiting_customer_confirmation',
    'reminders never complete an overdue delivery'
);

select ok(
    exists (
        select 1
        from public.payment_notification_outbox outbox
        where outbox.delivery_request_id = 'd6200000-0000-4000-8000-000000000062'
          and outbox.notification_type = 'customer_confirmation_reminder_customer'
    ),
    'customer reminder is queued through the outbox'
);

select ok(
    exists (
        select 1
        from public.payment_notification_outbox outbox
        where outbox.delivery_request_id = 'd6200000-0000-4000-8000-000000000062'
          and outbox.notification_type = 'customer_confirmation_overdue_admin'
    ),
    'overdue confirmation is surfaced to administrators'
);

select ok(
    exists (
        select 1
        from public.payment_notification_outbox outbox
        where outbox.delivery_request_id = 'd6100000-0000-4000-8000-000000000061'
          and outbox.notification_type = 'customer_confirmation_reminder_customer'
    ),
    'a resolved delivery issue does not suppress a later confirmation reminder'
);

select ok(
    not exists (
        select 1
        from public.payment_notification_outbox outbox
        where outbox.delivery_request_id = 'd6300000-0000-4000-8000-000000000063'
          and outbox.notification_type = 'customer_confirmation_reminder_customer'
    ),
    'any open customer support issue suppresses confirmation reminders'
);

select is(
    (public.get_admin_operations_dashboard(
        'awaiting_customer_confirmation', 5, 0
    )->'counts'->>'awaiting_customer_confirmation')::integer,
    3,
    'admin dashboard counts awaiting customer confirmation including open disputes'
);

select ok(
    (public.list_admin_delivery_exceptions(5, 0)->>'total')::integer >= 1,
    'open overdue confirmations and unresolved problems appear in the exceptions queue'
);

select * from finish();
rollback;
