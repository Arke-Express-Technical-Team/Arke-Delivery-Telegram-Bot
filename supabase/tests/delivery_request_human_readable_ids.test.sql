begin;

select plan(9);

select has_column(
    'public', 'delivery_requests', 'reference_code',
    'delivery requests store a human-readable reference code'
);
select col_not_null(
    'public', 'delivery_requests', 'reference_code',
    'every persisted delivery request has a reference code'
);
select has_index(
    'public', 'delivery_requests', 'delivery_requests_reference_code_unique_idx',
    'reference codes are unique at the database level'
);
select has_trigger(
    'public', 'delivery_requests', 'delivery_requests_assign_reference_code',
    'the database generates a reference code for every new delivery request'
);

create temporary table human_request_code_samples (
    id uuid primary key,
    reference_code text not null
);

select lives_ok(
    $test$
        do $$
        declare
            v_id uuid;
            v_code text;
            v_counter integer;
        begin
            for v_counter in 1..5 loop
                v_id := gen_random_uuid();
                insert into public.delivery_requests (
                    id, customer_telegram_id,
                    pickup_location_id, pickup_location_name, pickup_location_category,
                    dropoff_location_id, dropoff_location_name, dropoff_location_category,
                    amount, currency, status
                ) values (
                    v_id, 778899,
                    'request-code-pickup-' || v_counter, 'Request Code Pickup', 'other',
                    'request-code-dropoff-' || v_counter, 'Request Code Dropoff', 'other',
                    700.00, 'NGN', 'pending_payment'
                ) returning reference_code into v_code;

                insert into human_request_code_samples (id, reference_code)
                values (v_id, v_code);
            end loop;
        end;
        $$;
    $test$,
    'multiple new requests receive database-generated references'
);
select ok(
    (select bool_and(reference_code ~ '^ARK-[A-Z0-9]{4}$')
     from human_request_code_samples),
    'generated references use the ARK-XXXX uppercase alphanumeric format'
);
select is(
    (select count(distinct reference_code)::integer from human_request_code_samples),
    5,
    'generated references are distinct across multiple requests'
);
select lives_ok(
    $test$
        do $$
        begin
            begin
                insert into public.delivery_requests (
                    customer_telegram_id,
                    pickup_location_id, pickup_location_name, pickup_location_category,
                    dropoff_location_id, dropoff_location_name, dropoff_location_category,
                    amount, currency, status, reference_code
                ) values (
                    778899,
                    'duplicate-code-pickup', 'Duplicate Code Pickup', 'other',
                    'duplicate-code-dropoff', 'Duplicate Code Dropoff', 'other',
                    700.00, 'NGN', 'pending_payment',
                    (select reference_code from human_request_code_samples limit 1)
                );
                raise exception 'duplicate reference code was unexpectedly accepted';
            exception when unique_violation then
                null;
            end;
        end;
        $$;
    $test$,
    'the unique constraint rejects a duplicate reference code'
);
select lives_ok(
    $test$
        insert into public.payments (
            delivery_request_id, provider, provider_reference, amount, currency, status
        )
        select id, 'paystack', 'human-reference-compatibility-test',
               700.00, 'NGN', 'pending'
        from human_request_code_samples
        order by id
        limit 1
    $test$,
    'payment rows continue to reference delivery UUIDs'
);

select * from finish();
rollback;
