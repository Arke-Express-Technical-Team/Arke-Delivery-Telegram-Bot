begin;

select no_plan();

select has_column('public', 'delivery_requests', 'paid_at', 'payment milestone timestamp is stored');
select has_column('public', 'delivery_requests', 'in_progress_at', 'in-progress milestone timestamp is stored');
select has_column('public', 'delivery_requests', 'assigned_courier_telegram_id', 'courier assignment ID is stored without creating a courier role');
select has_column('public', 'delivery_requests', 'assigned_at', 'courier assignment time is stored separately');
select has_column('public', 'delivery_requests', 'delivery_reported_at', 'delivery-reported time is stored separately');
select has_column('public', 'delivery_requests', 'completed_at', 'completion time is stored');
select has_column('public', 'delivery_requests', 'cancelled_at', 'cancellation time is stored');

select ok(
    (select pg_get_constraintdef(oid) like '%awaiting_customer_confirmation%'
     from pg_constraint
     where conrelid = 'public.delivery_requests'::regclass
       and conname = 'delivery_requests_status_check'),
    'delivery status constraint includes awaiting_customer_confirmation'
);

select has_function(
    'public',
    'transition_delivery_request_status',
    array['uuid', 'text', 'text'],
    'conditional lifecycle transition RPC exists'
);
select has_function(
    'public',
    'list_customer_delivery_requests',
    array['bigint', 'text', 'integer', 'integer'],
    'customer delivery list RPC exists'
);
select has_function(
    'public',
    'get_customer_delivery_request',
    array['uuid', 'bigint'],
    'customer delivery details RPC exists'
);

select ok(
    not has_function_privilege(
        'anon',
        'public.list_customer_delivery_requests(bigint,text,integer,integer)',
        'EXECUTE'
    ),
    'anonymous clients cannot execute customer delivery list RPC'
);
select ok(
    not has_function_privilege(
        'authenticated',
        'public.get_customer_delivery_request(uuid,bigint)',
        'EXECUTE'
    ),
    'authenticated clients cannot execute customer delivery detail RPC'
);
select ok(
    has_function_privilege(
        'service_role',
        'public.get_customer_delivery_request(uuid,bigint)',
        'EXECUTE'
    ),
    'trusted bot service can execute customer delivery detail RPC'
);

insert into public.delivery_requests (
    id, customer_telegram_id, pickup_location_id, pickup_location_name,
    pickup_location_category, dropoff_location_id, dropoff_location_name,
    dropoff_location_category, amount, currency, status
) values
(
    'd3000000-0000-4000-8000-000000000003', 300300,
    'phase-one-pickup', 'Phase One Pickup', 'other',
    'phase-one-dropoff', 'Phase One Dropoff', 'female_hall',
    850.00, 'NGN', 'pending_payment'
),
(
    'd3000000-0000-4000-8000-000000000004', 300300,
    'history-pickup', 'History Pickup', 'other',
    'history-dropoff', 'History Dropoff', 'male_hall',
    900.00, 'NGN', 'pending_payment'
),
(
    'd3000000-0000-4000-8000-000000000005', 400400,
    'other-customer-pickup', 'Other Customer Pickup', 'other',
    'other-customer-dropoff', 'Other Customer Dropoff', 'female_hall',
    700.00, 'NGN', 'pending_payment'
);

select is(
    (public.transition_delivery_request_status(
        'd3000000-0000-4000-8000-000000000003',
        'pending_payment',
        'paid'
    )->>'status'),
    'paid',
    'pending payment can transition to paid'
);
select ok(
    (select paid_at is not null
     from public.delivery_requests
     where id = 'd3000000-0000-4000-8000-000000000003'),
    'paid transition records its milestone timestamp'
);
select ok(
    (public.transition_delivery_request_status(
        'd3000000-0000-4000-8000-000000000003',
        'pending_payment',
        'paid'
    )->>'paid_at') is not null,
    'repeated transition to the current target is idempotent'
);

select is(
    (public.transition_delivery_request_status(
        'd3000000-0000-4000-8000-000000000003',
        'paid',
        'accepted'
    )->>'status'),
    'accepted',
    'paid request can transition to accepted'
);
select ok(
    (select accepted_at is not null
     from public.delivery_requests
     where id = 'd3000000-0000-4000-8000-000000000003'),
    'accepted transition records its milestone timestamp'
);

update public.delivery_requests
   set assigned_courier_telegram_id = 555001,
       assigned_at = now()
 where id = 'd3000000-0000-4000-8000-000000000003';

select is(
    (public.transition_delivery_request_status(
        'd3000000-0000-4000-8000-000000000003',
        'accepted',
        'in_progress'
    )->>'status'),
    'in_progress',
    'accepted request can enter progress only after assignment data exists'
);
select ok(
    (select in_progress_at is not null
     from public.delivery_requests
     where id = 'd3000000-0000-4000-8000-000000000003'),
    'in-progress transition records its own milestone timestamp'
);
select ok(
    (select assigned_at is not null and assigned_courier_telegram_id = 555001
     from public.delivery_requests
     where id = 'd3000000-0000-4000-8000-000000000003'),
    'assignment ID and assignment time remain distinct from delivery progress'
);

select is(
    (public.transition_delivery_request_status(
        'd3000000-0000-4000-8000-000000000003',
        'in_progress',
        'awaiting_customer_confirmation'
    )->>'status'),
    'awaiting_customer_confirmation',
    'in-progress request can be reported delivered'
);
select ok(
    (select delivery_reported_at is not null
     from public.delivery_requests
     where id = 'd3000000-0000-4000-8000-000000000003'),
    'delivery-reported transition records its timestamp'
);

select is(
    (public.transition_delivery_request_status(
        'd3000000-0000-4000-8000-000000000003',
        'awaiting_customer_confirmation',
        'completed'
    )->>'status'),
    'completed',
    'customer-confirmation state can transition to completed'
);
select ok(
    (select completed_at is not null
     from public.delivery_requests
     where id = 'd3000000-0000-4000-8000-000000000003'),
    'completion transition records its timestamp'
);

select throws_ok(
    $test$select public.transition_delivery_request_status(
        'd3000000-0000-4000-8000-000000000003',
        'completed',
        'in_progress'
    )$test$,
    'P0001',
    'Invalid delivery request status transition: completed -> in_progress',
    'terminal completed requests cannot transition back to progress'
);

select is(
    (public.list_customer_delivery_requests(300300, 'active', 5, 0)->>'total')::integer,
    1,
    'active list contains only the caller own active requests'
);
select is(
    (public.list_customer_delivery_requests(300300, 'history', 5, 0)->>'total')::integer,
    1,
    'history list contains only completed or cancelled requests'
);
select is(
    (public.list_customer_delivery_requests(999999, 'active', 5, 0)->>'total')::integer,
    0,
    'another customer cannot see these delivery requests'
);
select is(
    (public.get_customer_delivery_request(
        'd3000000-0000-4000-8000-000000000003',
        300300
    )->>'reference_code') is not null,
    true,
    'customer can retrieve their own request details'
);
select is(
    public.get_customer_delivery_request(
        'd3000000-0000-4000-8000-000000000003',
        999999
    ),
    null,
    'customer details RPC returns no record for another customer'
);

select * from finish();
rollback;
