begin;

select plan(13);

select has_column(
    'public',
    'delivery_requests',
    'confirmation_idempotency_key',
    'delivery requests persist their Telegram confirmation key'
);
select has_index(
    'public',
    'delivery_requests',
    'delivery_requests_confirmation_idempotency_key_idx',
    'confirmation keys are unique across application instances'
);

select lives_ok(
    $test$
        insert into public.delivery_requests (
            id,
            customer_telegram_id,
            pickup_location_id,
            pickup_location_name,
            pickup_location_category,
            dropoff_location_id,
            dropoff_location_name,
            dropoff_location_category,
            amount,
            currency,
            status,
            confirmation_idempotency_key
        ) values (
            'd3000000-0000-4000-8000-000000000003',
            778899,
            'idempotent-pickup',
            'Idempotent Pickup',
            'other',
            'idempotent-dropoff',
            'Idempotent Dropoff',
            'female_hall',
            700.00,
            'NGN',
            'pending_payment',
            'telegram:778899:321'
        )
    $test$,
    'the first confirmation creates a delivery request'
);
select is(
    (
        select count(*)::integer
        from public.delivery_requests
        where confirmation_idempotency_key = 'telegram:778899:321'
    ),
    1,
    'one row exists for the confirmation key'
);
select is(
    (
        with duplicate_insert as (
            insert into public.delivery_requests (
                customer_telegram_id,
                pickup_location_id,
                pickup_location_name,
                pickup_location_category,
                dropoff_location_id,
                dropoff_location_name,
                dropoff_location_category,
                amount,
                currency,
                status,
                confirmation_idempotency_key
            ) values (
                778899,
                'idempotent-pickup',
                'Idempotent Pickup',
                'other',
                'idempotent-dropoff',
                'Idempotent Dropoff',
                'female_hall',
                700.00,
                'NGN',
                'pending_payment',
                'telegram:778899:321'
            )
            on conflict (confirmation_idempotency_key) do nothing
            returning id
        )
        select count(*)::integer from duplicate_insert
    ),
    0,
    'a repeated confirmation key does not insert another request'
);
select is(
    (
        select count(*)::integer
        from public.delivery_requests
        where confirmation_idempotency_key = 'telegram:778899:321'
    ),
    1,
    'the unique confirmation key still identifies exactly one request'
);
select is(
    (
        select confirmation_idempotency_key
        from public.delivery_requests
        where id = 'd3000000-0000-4000-8000-000000000003'
    ),
    'telegram:778899:321',
    'the persisted request retains the original confirmation key'
);

create temporary table concurrent_webhook_event as
select (
    public.enqueue_paystack_webhook_event(
        'paystack:test-worker-lease',
        'charge.success',
        null,
        '{"event":"charge.success","data":{"reference":"no-payment-reference"}}'::jsonb
    )->>'id'
)::uuid as id;

select is(
    (
        public.enqueue_paystack_webhook_event(
            'paystack:test-worker-lease',
            'charge.success',
            null,
            '{"event":"charge.success","data":{"reference":"no-payment-reference"}}'::jsonb
        )->>'duplicate'
    ),
    'true',
    'concurrent/retried delivery with the same provider event key is deduplicated'
);
select is(
    (
        select count(*)::integer
        from public.payment_events
        where provider_event_id = 'paystack:test-worker-lease'
    ),
    1,
    'duplicate provider event intake creates only one queue row'
);
select is(
    (select count(*)::integer from public.claim_paystack_webhook_events(1)),
    1,
    'the first worker claims the queued event'
);
select is(
    (select count(*)::integer from public.claim_paystack_webhook_events(1)),
    0,
    'a second worker cannot claim an event while its lease is active'
);
select is(
    (
        select processing_status
        from public.payment_events
        where id = (select id from concurrent_webhook_event)
    ),
    'processing',
    'the event remains leased to its first worker'
);

select * from finish();
rollback;
