begin;

select plan(33);

-- Verify repeated acceptance and competing-admin attempts are non-destructive.

select has_column('public', 'delivery_requests', 'accepted_by_telegram_id', 'acceptance records the administrator numeric Telegram ID');
select has_column('public', 'delivery_requests', 'accepted_at', 'acceptance records its timestamp');
select has_function('public', 'list_paid_delivery_requests', array['integer', 'integer'], 'paid dashboard listing is provided through a database RPC');
select has_function('public', 'get_paid_delivery_request', array['uuid'], 'paid request details are provided through a database RPC');
select has_function('public', 'accept_paid_delivery_request', array['uuid', 'bigint'], 'paid-only acceptance is enforced through a database RPC');
select ok(
    has_function_privilege('service_role', 'public.accept_paid_delivery_request(uuid,bigint)', 'EXECUTE'),
    'trusted service role can execute the acceptance RPC'
);
select ok(
    not has_function_privilege('anon', 'public.accept_paid_delivery_request(uuid,bigint)', 'EXECUTE'),
    'anonymous clients cannot execute the acceptance RPC'
);
select ok(
    exists (
        select 1 from pg_indexes
        where schemaname = 'public'
          and tablename = 'payment_notification_outbox'
          and indexname = 'payment_notification_outbox_recipient_unique'
    ),
    'outbox idempotency is scoped to payment event, notification type, and recipient'
);

insert into public.delivery_requests (
    id, customer_telegram_id, customer_telegram_username,
    pickup_location_id, pickup_location_name, pickup_location_category,
    dropoff_location_id, dropoff_location_name, dropoff_location_category,
    amount, currency, status, reference_code
) values
(
    'd3100000-0000-4000-8000-000000000031', 778831, 'paid_customer',
    'peter', 'Peter', 'male_hall',
    'lydia', 'Lydia', 'female_hall',
    850.00, 'NGN', 'pending_payment', 'ARK-PD31'
),
(
    'd3200000-0000-4000-8000-000000000032', 778832, 'unpaid_customer',
    'chapel', 'Chapel', 'other',
    'deborah', 'Deborah', 'female_hall',
    800.00, 'NGN', 'pending_payment', 'ARK-UP32'
),
(
    'd3300000-0000-4000-8000-000000000033', 778833, 'failed_customer',
    'john', 'John', 'male_hall',
    'mary', 'Mary', 'female_hall',
    750.00, 'NGN', 'pending_payment', 'ARK-FL33'
);

insert into public.payments (
    id, delivery_request_id, provider, provider_reference, amount, currency, status
) values
(
    'a3100000-0000-4000-8000-000000000031',
    'd3100000-0000-4000-8000-000000000031',
    'paystack', 'admin-paid-reference', 850.00, 'NGN', 'pending'
),
(
    'a3200000-0000-4000-8000-000000000032',
    'd3200000-0000-4000-8000-000000000032',
    'paystack', 'admin-unpaid-reference', 800.00, 'NGN', 'pending'
),
(
    'a3300000-0000-4000-8000-000000000033',
    'd3300000-0000-4000-8000-000000000033',
    'paystack', 'admin-failed-reference', 750.00, 'NGN', 'failed'
);

insert into public.payment_events (
    id, payment_id, provider, provider_event_id, event_type, payload, processing_status
) values
(
    'e3100000-0000-4000-8000-000000000031',
    'a3100000-0000-4000-8000-000000000031',
    'paystack', 'paystack:admin-review-paid', 'charge.success',
    '{"event":"charge.success","data":{"reference":"admin-paid-reference"}}'::jsonb,
    'processing'
),
(
    'e3300000-0000-4000-8000-000000000033',
    'a3300000-0000-4000-8000-000000000033',
    'paystack', 'paystack:admin-review-failed', 'charge.failed',
    '{"event":"charge.failed","data":{"reference":"admin-failed-reference"}}'::jsonb,
    'processing'
);

select is(
    (public.complete_paystack_webhook_event(
        'e3100000-0000-4000-8000-000000000031',
        'admin-paid-reference',
        true,
        'admin-paid-transaction',
        'card',
        '{"channel":"card"}'::jsonb,
        array[900001::bigint, 900002::bigint, 900001::bigint]
    )->>'delivery_request_paid'),
    'true',
    'verified successful payment transitions the request to paid'
);
select is(
    (select status from public.payments where id = 'a3100000-0000-4000-8000-000000000031'),
    'success',
    'successful Paystack verification marks the payment successful'
);
select is(
    (select count(*)::integer from public.payment_notification_outbox
     where payment_event_id = 'e3100000-0000-4000-8000-000000000031'),
    3,
    'one customer and two distinct administrator notifications are queued atomically'
);
select is(
    (select count(*)::integer from public.payment_notification_outbox
     where payment_event_id = 'e3100000-0000-4000-8000-000000000031'
       and notification_type = 'admin_paid_request'),
    2,
    'duplicate configured administrator IDs do not create duplicate recipients'
);
select is(
    (public.complete_paystack_webhook_event(
        'e3100000-0000-4000-8000-000000000031',
        'admin-paid-reference',
        true,
        'admin-paid-transaction',
        'card',
        '{"channel":"card"}'::jsonb,
        array[900001::bigint, 900002::bigint]
    )->>'duplicate'),
    'true',
    'reprocessing an already completed payment event is idempotent'
);
select is(
    (select count(*)::integer from public.payment_notification_outbox
     where payment_event_id = 'e3100000-0000-4000-8000-000000000031'),
    3,
    'duplicate payment completion does not enqueue additional recipients'
);

select is(
    (public.list_paid_delivery_requests(5, 0)->>'total')::integer,
    1,
    'paid dashboard excludes pending-payment and failed requests'
);
select is(
    (public.get_paid_delivery_request('d3100000-0000-4000-8000-000000000031')->>'payment_status'),
    'success',
    'paid request detail includes the successful payment status'
);
select is(
    public.accept_paid_delivery_request(
        'd3200000-0000-4000-8000-000000000032',
        900001
    ),
    null::jsonb,
    'unpaid delivery request cannot be accepted'
);
select is(
    (public.accept_paid_delivery_request(
        'd3100000-0000-4000-8000-000000000031',
        900001
    )->>'status'),
    'accepted',
    'paid request can be accepted'
);
select is(
    (select count(*)::integer
     from public.payment_notification_outbox
     where delivery_request_id = 'd3100000-0000-4000-8000-000000000031'
       and notification_type = 'delivery_accepted'),
    1,
    'acceptance queues one customer notification in the same transaction'
);
select is(
    (select telegram_chat_id
     from public.payment_notification_outbox
     where delivery_request_id = 'd3100000-0000-4000-8000-000000000031'
       and notification_type = 'delivery_accepted'),
    778831::bigint,
    'acceptance notification is addressed to the delivery customer'
);
select is(
    (select payment_event_id
     from public.payment_notification_outbox
     where delivery_request_id = 'd3100000-0000-4000-8000-000000000031'
       and notification_type = 'delivery_accepted'),
    null::uuid,
    'acceptance notification is not tied to a Paystack event'
);
select is(
    (select accepted_by_telegram_id
     from public.delivery_requests
     where id = 'd3100000-0000-4000-8000-000000000031'),
    900001::bigint,
    'accepted request records which administrator accepted it'
);
select ok(
    (select accepted_at is not null
     from public.delivery_requests
     where id = 'd3100000-0000-4000-8000-000000000031'),
    'accepted request records the acceptance timestamp'
);
create temporary table admin_acceptance_snapshot as
select accepted_at
from public.delivery_requests
where id = 'd3100000-0000-4000-8000-000000000031';

select is(
    (public.accept_paid_delivery_request(
        'd3100000-0000-4000-8000-000000000031',
        900001
    )->>'status'),
    'accepted',
    'the winning administrator can retry acceptance idempotently'
);
select is(
    (select count(*)::integer
     from public.payment_notification_outbox
     where delivery_request_id = 'd3100000-0000-4000-8000-000000000031'
       and notification_type = 'delivery_accepted'),
    1,
    'same-admin retries do not enqueue duplicate customer notifications'
);
select is(
    public.accept_paid_delivery_request(
        'd3100000-0000-4000-8000-000000000031',
        900002
    ),
    null::jsonb,
    'a different administrator cannot accept an already accepted request'
);
select is(
    (select accepted_by_telegram_id
     from public.delivery_requests
     where id = 'd3100000-0000-4000-8000-000000000031'),
    900001::bigint,
    'a competing administrator cannot overwrite the winning administrator'
);
select is(
    (select accepted_at
     from public.delivery_requests
     where id = 'd3100000-0000-4000-8000-000000000031'),
    (select accepted_at from admin_acceptance_snapshot),
    'retries and competing attempts do not change the original acceptance timestamp'
);
select is(
    public.get_paid_delivery_request('d3100000-0000-4000-8000-000000000031'),
    null::jsonb,
    'accepted request is no longer available in paid-only request details'
);
select is(
    (public.list_paid_delivery_requests(5, 0)->>'total')::integer,
    0,
    'accepted requests disappear from the awaiting-review dashboard'
);

select is(
    (public.complete_paystack_webhook_event(
        'e3300000-0000-4000-8000-000000000033',
        'admin-failed-reference',
        false,
        null,
        null,
        '{}'::jsonb,
        array[900001::bigint, 900002::bigint]
    )->>'delivery_request_paid'),
    'false',
    'failed payment processing does not transition the delivery to paid'
);
select is(
    (select status from public.delivery_requests
     where id = 'd3300000-0000-4000-8000-000000000033'),
    'pending_payment',
    'failed payment leaves the request pending payment'
);
select is(
    (select count(*)::integer from public.payment_notification_outbox
     where payment_event_id = 'e3300000-0000-4000-8000-000000000033'),
    0,
    'failed payment does not enqueue customer or administrator notifications'
);

select * from finish();
rollback;
