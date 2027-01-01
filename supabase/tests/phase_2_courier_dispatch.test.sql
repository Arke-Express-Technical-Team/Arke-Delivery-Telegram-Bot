begin;

select no_plan();

select has_table('public', 'delivery_operation_events', 'delivery operation events are persisted');
select has_column('public', 'payment_notification_outbox', 'delivery_event_id', 'operational notifications are linked to delivery events');
select has_column('public', 'payment_notification_outbox', 'notification_payload', 'notification payload is persisted');
select has_function('public', 'assign_courier_to_delivery_request', array['uuid', 'bigint', 'bigint', 'text'], 'dispatch assignment is transactional');
select has_function('public', 'reassign_delivery_request_courier', array['uuid', 'bigint', 'bigint', 'bigint', 'text', 'text'], 'courier reassignment is transactional');
select has_function('public', 'report_delivery_to_customer', array['uuid', 'bigint', 'text'], 'courier delivery reports are scoped');
select has_function('public', 'confirm_delivery_receipt', array['uuid', 'bigint', 'bigint[]', 'text'], 'customer receipt confirmation is transactional');
select has_function('public', 'list_courier_delivery_requests', array['bigint', 'text', 'integer', 'integer'], 'courier lists are scoped in the database');
select ok(
    has_function_privilege('service_role', 'public.assign_courier_to_delivery_request(uuid,bigint,bigint,text)', 'EXECUTE'),
    'service role can assign couriers'
);
select ok(
    not has_function_privilege('anon', 'public.assign_courier_to_delivery_request(uuid,bigint,bigint,text)', 'EXECUTE'),
    'anonymous clients cannot assign couriers'
);
select ok(
    (select relrowsecurity from pg_class where oid = 'public.delivery_operation_events'::regclass),
    'operation history has row level security enabled'
);

insert into public.delivery_requests (
    id, customer_telegram_id, customer_telegram_username,
    pickup_location_id, pickup_location_name, pickup_location_category,
    dropoff_location_id, dropoff_location_name, dropoff_location_category,
    amount, currency, status, reference_code, accepted_at
) values
(
    'd5100000-0000-4000-8000-000000000051', 775051, 'phase2_customer',
    'chapel', 'Chapel', 'other', 'deborah', 'Deborah', 'female_hall',
    850.00, 'NGN', 'accepted', 'ARK-P251', now()
),
(
    'd5200000-0000-4000-8000-000000000052', 775052, 'phase2_customer_two',
    'peter', 'Peter', 'male_hall', 'lydia', 'Lydia', 'female_hall',
    850.00, 'NGN', 'accepted', 'ARK-P252', now()
);

insert into public.payments (
    id, delivery_request_id, provider, provider_reference, amount, currency, status
) values
(
    'a5100000-0000-4000-8000-000000000051',
    'd5100000-0000-4000-8000-000000000051',
    'paystack', 'phase2-paid-51', 850.00, 'NGN', 'success'
),
(
    'a5200000-0000-4000-8000-000000000052',
    'd5200000-0000-4000-8000-000000000052',
    'paystack', 'phase2-paid-52', 850.00, 'NGN', 'success'
);

select is(
    (public.assign_courier_to_delivery_request(
        'd5100000-0000-4000-8000-000000000051', 990051, 880051, 'phase2:assign:51'
    )->>'status'),
    'in_progress',
    'assignment dispatches immediately and starts the delivery'
);
select is(
    (select assigned_courier_telegram_id
     from public.delivery_requests where id = 'd5100000-0000-4000-8000-000000000051'),
    880051::bigint,
    'the assigned courier numeric Telegram ID is persisted'
);
select ok(
    (select assigned_at is not null and in_progress_at is not null
     from public.delivery_requests where id = 'd5100000-0000-4000-8000-000000000051'),
    'assignment and in-progress milestones are both recorded'
);
select is(
    (select count(*)::integer from public.delivery_operation_events
     where idempotency_key = 'phase2:assign:51'),
    1,
    'assignment writes exactly one audit event'
);
select is(
    (select count(*)::integer from public.payment_notification_outbox
     where delivery_event_id = (
        select id from public.delivery_operation_events where idempotency_key = 'phase2:assign:51'
     )),
    2,
    'assignment queues one customer and one courier notification atomically'
);
select is(
    (public.assign_courier_to_delivery_request(
        'd5100000-0000-4000-8000-000000000051', 990051, 880051, 'phase2:assign:51'
    )->>'status'),
    'in_progress',
    'repeated assignment with the same operation key is idempotent'
);
select is(
    (select count(*)::integer from public.payment_notification_outbox
     where delivery_request_id = 'd5100000-0000-4000-8000-000000000051'
       and notification_type in ('delivery_dispatched_customer', 'delivery_assigned_courier')),
    2,
    'repeated assignment does not duplicate notifications'
);
select throws_ok(
    $test$select public.assign_courier_to_delivery_request(
        'd5200000-0000-4000-8000-000000000052', 990052, 880052, 'phase2:assign:51'
    )$test$,
    'P0001',
    'Idempotency key was reused for another operation',
    'a request in another operation cannot reuse an occupied idempotency key'
);

select is(
    (public.list_courier_delivery_requests(880051, 'active', 5, 0)->>'total')::integer,
    1,
    'courier queue includes only requests assigned to that courier'
);
select is(
    public.get_courier_delivery_request(
        'd5100000-0000-4000-8000-000000000051', 880052
    ),
    null::jsonb,
    'another courier cannot retrieve a request detail'
);
select is(
    (public.get_courier_delivery_request(
        'd5100000-0000-4000-8000-000000000051', 880051
    )->>'reference_code'),
    'ARK-P251',
    'assigned courier can retrieve necessary route details'
);
select ok(
    not (public.get_courier_delivery_request(
        'd5100000-0000-4000-8000-000000000051', 880051
    ) ? 'customer_telegram_id'),
    'courier projection does not expose customer Telegram identity'
);

select is(
    (public.report_delivery_to_customer(
        'd5100000-0000-4000-8000-000000000051', 880051, 'phase2:reported:51'
    )->>'status'),
    'awaiting_customer_confirmation',
    'courier handoff report waits for customer confirmation'
);
select ok(
    (select delivery_reported_at is not null
     from public.delivery_requests where id = 'd5100000-0000-4000-8000-000000000051'),
    'delivery reported timestamp is recorded'
);
select is(
    (select count(*)::integer from public.payment_notification_outbox
     where delivery_request_id = 'd5100000-0000-4000-8000-000000000051'
       and notification_type = 'delivery_reported_customer'),
    1,
    'customer receives one delivery report notification'
);
select is(
    public.report_delivery_to_customer(
        'd5100000-0000-4000-8000-000000000051', 880052, 'phase2:wrong-courier'
    ),
    null::jsonb,
    'a courier who is not assigned cannot report the delivery'
);
select is(
    (public.confirm_delivery_receipt(
        'd5100000-0000-4000-8000-000000000051',
        775051,
        array[990051::bigint, 990052::bigint, 990051::bigint],
        'phase2:confirmed:51'
    )->>'status'),
    'completed',
    'customer confirmation completes the delivery'
);
select ok(
    (select completed_at is not null
     from public.delivery_requests where id = 'd5100000-0000-4000-8000-000000000051'),
    'customer confirmation records completed_at'
);
select is(
    (select count(*)::integer from public.payment_notification_outbox
     where delivery_event_id = (
        select id from public.delivery_operation_events where idempotency_key = 'phase2:confirmed:51'
     )),
    4,
    'completion notifies customer, courier, and each distinct configured admin'
);
select is(
    (public.confirm_delivery_receipt(
        'd5100000-0000-4000-8000-000000000051',
        775051,
        array[990051::bigint, 990052::bigint],
        'phase2:confirmed:51'
    )->>'status'),
    'completed',
    'repeated customer confirmation is idempotent'
);
select is(
    (select count(*)::integer from public.delivery_operation_events
     where delivery_request_id = 'd5100000-0000-4000-8000-000000000051'
       and event_type = 'delivery_confirmed'),
    1,
    'repeated confirmation creates no duplicate event'
);
select is(
    public.confirm_delivery_receipt(
        'd5100000-0000-4000-8000-000000000051',
        775099,
        array[]::bigint[],
        'phase2:other-customer'
    ),
    null::jsonb,
    'another customer cannot confirm the request'
);

select is(
    (public.assign_courier_to_delivery_request(
        'd5200000-0000-4000-8000-000000000052', 990052, 880052, 'phase2:assign:52'
    )->>'status'),
    'in_progress',
    'second accepted delivery can be assigned independently'
);
select is(
    (public.reassign_delivery_request_courier(
        'd5200000-0000-4000-8000-000000000052',
        990052, 880052, 880053, 'Courier workload changed', 'phase2:reassign:52'
    )->>'assigned_courier_telegram_id'),
    '880053',
    'admin can reassign in-progress work to a different courier'
);
select is(
    (select status from public.delivery_requests where id = 'd5200000-0000-4000-8000-000000000052'),
    'in_progress',
    'reassignment keeps delivery in progress'
);
select is(
    (select count(*)::integer from public.payment_notification_outbox
     where delivery_event_id = (
        select id from public.delivery_operation_events where idempotency_key = 'phase2:reassign:52'
     )),
    2,
    'reassignment notifies both affected couriers'
);
select is(
    (select reason from public.delivery_operation_events where idempotency_key = 'phase2:reassign:52'),
    'Courier workload changed',
    'reassignment reason is retained in the event log'
);
select is(
    public.reassign_delivery_request_courier(
        'd5100000-0000-4000-8000-000000000051',
        990051, 880051, 880054, 'Wrong stage', 'phase2:invalid-reassign'
    ),
    null::jsonb,
    'completed work cannot be reassigned'
);

select is(
    public.report_courier_unable_to_deliver(
        'd5200000-0000-4000-8000-000000000052',
        880053, 'I cannot complete this delivery', array[990051::bigint],
        'phase2:courier-exception:52'
    ),
    true,
    'assigned courier can report an inability to deliver'
);
select is(
    (select status from public.delivery_requests where id = 'd5200000-0000-4000-8000-000000000052'),
    'in_progress',
    'courier exception leaves status unchanged for admin follow-up'
);
select is(
    (select count(*)::integer from public.payment_notification_outbox
     where delivery_event_id = (
        select id from public.delivery_operation_events where idempotency_key = 'phase2:courier-exception:52'
     )),
    1,
    'courier inability is notified to configured admins'
);
select is(
    (public.report_delivery_to_customer(
        'd5200000-0000-4000-8000-000000000052', 880053, 'phase2:reported:52'
    )->>'status'),
    'awaiting_customer_confirmation',
    'replacement courier can report the delivery'
);
select is(
    public.report_customer_delivery_problem(
        'd5200000-0000-4000-8000-000000000052',
        775052, 'The delivered package has a problem',
        array[990051::bigint, 990052::bigint], 'phase2:customer-problem:52'
    ),
    true,
    'customer can report a problem while confirming receipt'
);
select is(
    (select status from public.delivery_requests where id = 'd5200000-0000-4000-8000-000000000052'),
    'awaiting_customer_confirmation',
    'customer problem report does not complete or cancel the delivery'
);
select is(
    (select count(*)::integer from public.payment_notification_outbox
     where delivery_event_id = (
        select id from public.delivery_operation_events where idempotency_key = 'phase2:customer-problem:52'
     )),
    2,
    'customer delivery problem is notified to each distinct configured admin'
);
select is(
    public.report_customer_delivery_problem(
        'd5100000-0000-4000-8000-000000000051',
        775051, 'The delivered item is not what I expected',
        array[990051::bigint], 'phase2:customer-problem:51'
    ),
    false,
    'a customer cannot report a problem after completion'
);

select * from finish();
rollback;
