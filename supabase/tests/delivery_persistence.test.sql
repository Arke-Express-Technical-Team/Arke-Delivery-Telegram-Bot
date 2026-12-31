begin;

select plan(69);

select has_table('public', 'delivery_requests', 'delivery requests table exists');
select has_table('public', 'payments', 'payments table exists');
select has_table('public', 'payment_events', 'payment events table exists');

select has_column('public', 'delivery_requests', 'customer_telegram_id', 'customer Telegram ID is persisted');
select has_column('public', 'delivery_requests', 'pickup_location_category', 'pickup category is persisted for retrieval');
select has_column('public', 'delivery_requests', 'dropoff_location_category', 'drop-off category is persisted for retrieval');
select has_column('public', 'delivery_requests', 'amount', 'delivery amount is persisted as a decimal column');
select has_column('public', 'payments', 'customer_email', 'customer email is persisted for payment attempts');
select ok(
    (select column_default like '%pending_payment%'
     from information_schema.columns
     where table_schema = 'public' and table_name = 'delivery_requests' and column_name = 'status'),
    'new delivery requests await payment'
);
select ok(
    (select pg_get_constraintdef(oid) like '%pending_payment%'
       and pg_get_constraintdef(oid) like '%paid%'
       and pg_get_constraintdef(oid) like '%accepted%'
       and pg_get_constraintdef(oid) like '%in_progress%'
       and pg_get_constraintdef(oid) like '%completed%'
       and pg_get_constraintdef(oid) like '%cancelled%'
     from pg_constraint
     where conrelid = 'public.delivery_requests'::regclass
       and conname = 'delivery_requests_status_check'),
    'delivery status constraint contains the complete request lifecycle'
);

select ok(
    (select relrowsecurity from pg_class where oid = 'public.delivery_requests'::regclass),
    'RLS is enabled for delivery requests'
);
select ok(
    (select relrowsecurity from pg_class where oid = 'public.payments'::regclass),
    'RLS is enabled for payments'
);
select ok(
    (select relrowsecurity from pg_class where oid = 'public.payment_events'::regclass),
    'RLS is enabled for payment events'
);

select ok(
    not has_table_privilege('anon', 'public.delivery_requests', 'SELECT'),
    'anon cannot read delivery requests'
);
select ok(
    not has_table_privilege('authenticated', 'public.payments', 'SELECT'),
    'authenticated cannot read payment records'
);
select ok(
    has_table_privilege('service_role', 'public.delivery_requests', 'INSERT'),
    'service role can insert delivery requests'
);
select ok(
    has_table_privilege('service_role', 'public.delivery_requests', 'SELECT'),
    'service role can retrieve delivery requests'
);
select ok(
    has_table_privilege('service_role', 'public.delivery_requests', 'UPDATE'),
    'service role can update delivery request status'
);

select ok(
    (select pg_get_constraintdef(oid) like '%pending%'
       and pg_get_constraintdef(oid) like '%success%'
       and pg_get_constraintdef(oid) like '%failed%'
       and pg_get_constraintdef(oid) like '%abandoned%'
       and pg_get_constraintdef(oid) like '%reversed%'
       and pg_get_constraintdef(oid) like '%initialization_failed%'
     from pg_constraint
     where conrelid = 'public.payments'::regclass
       and conname = 'payments_status_check'),
    'payment status constraint contains all payment outcomes'
);
select ok(
    (select pg_get_constraintdef(oid) like '%card%'
       and pg_get_constraintdef(oid) like '%bank_transfer%'
     from pg_constraint
     where conrelid = 'public.payments'::regclass
       and conname = 'payments_payment_method_check'),
    'payment method constraint allows card and bank transfer'
);
select ok(
    exists (
        select 1 from pg_indexes
        where schemaname = 'public'
          and tablename = 'payments'
          and indexname = 'payments_provider_reference_key'
    ),
    'provider reference is unique'
);
select ok(
    exists (
        select 1 from pg_indexes
        where schemaname = 'public'
          and tablename = 'payment_events'
          and indexname = 'payment_events_provider_event_unique_idx'
    ),
    'provider event IDs have a unique index'
);
select ok(
    has_table_privilege('service_role', 'public.payments', 'INSERT'),
    'service role can insert payment attempts'
);



select has_table('public', 'payment_notification_outbox', 'payment notification outbox exists');
select has_column('public', 'payment_events', 'attempts', 'webhook processing attempts are persisted');
select has_column('public', 'payment_events', 'locked_until', 'webhook processing leases are persisted');
select has_column('public', 'payment_notification_outbox', 'status', 'notification delivery state is persisted');
select ok(
    (select relrowsecurity from pg_class
     where oid = 'public.payment_notification_outbox'::regclass),
    'RLS is enabled for payment notification outbox'
);
select ok(
    not has_table_privilege('anon', 'public.payment_notification_outbox', 'SELECT'),
    'anon cannot read payment notification outbox'
);
select has_function(
    'public',
    'enqueue_paystack_webhook_event',
    array['text', 'text', 'text', 'jsonb'],
    'signed webhook intake has a database RPC'
);
select has_function(
    'public',
    'complete_paystack_webhook_event',
    array['uuid', 'text', 'boolean', 'text', 'text', 'jsonb', 'bigint[]'],
    'atomic payment, delivery, and admin-notification completion has a database RPC'
);

insert into public.delivery_requests (
    id, customer_telegram_id, pickup_location_id, pickup_location_name,
    pickup_location_category, dropoff_location_id, dropoff_location_name,
    dropoff_location_category, amount, currency, status
) values (
    'd1000000-0000-4000-8000-000000000001', 778899,
    'atomic-pickup', 'Atomic Pickup', 'other',
    'atomic-dropoff', 'Atomic Dropoff', 'other',
    700.00, 'NGN', 'pending_payment'
);

insert into public.payments (
    id, delivery_request_id, provider, provider_reference,
    amount, currency, status
) values (
    'a1000000-0000-4000-8000-000000000001',
    'd1000000-0000-4000-8000-000000000001',
    'paystack', 'atomic-reference-test', 700.00, 'NGN', 'pending'
);

create temporary table atomic_webhook_test_event as
select (public.enqueue_paystack_webhook_event(
    'paystack:test-atomic-event',
    'charge.success',
    'atomic-reference-test',
    '{"event":"charge.success","data":{"reference":"atomic-reference-test"}}'::jsonb
)->>'id')::uuid as id;

select is(
    (public.enqueue_paystack_webhook_event(
        'paystack:test-atomic-event',
        'charge.success',
        'atomic-reference-test',
        '{"event":"charge.success","data":{"reference":"atomic-reference-test"}}'::jsonb
    )->>'duplicate'),
    'true',
    'duplicate webhook delivery resolves to the existing durable event'
);
select is(
    (select count(*)::integer from public.payment_events
     where provider_event_id = 'paystack:test-atomic-event'),
    1,
    'duplicate webhook delivery does not create a second event'
);

select is((select count(*)::integer from public.claim_paystack_webhook_events(10)), 1, 'one worker claims the queued event');
select is(
    (select processing_status from public.payment_events
     where id = (select id from atomic_webhook_test_event)),
    'processing',
    'claiming an event acquires a processing lease'
);

select is(
    (public.complete_paystack_webhook_event(
        (select id from atomic_webhook_test_event),
        'atomic-reference-test',
        true,
        'paystack-transaction-atomic',
        'bank_transfer',
        '{"channel":"bank"}'::jsonb
    )->>'duplicate'),
    'false',
    'first completion applies the atomic payment transition'
);
select is(
    (select processing_status from public.payment_events
     where id = (select id from atomic_webhook_test_event)),
    'processed',
    'atomic completion marks the webhook event processed'
);
select is(
    (select status from public.payments
     where provider_reference = 'atomic-reference-test'),
    'success',
    'atomic completion marks the payment successful'
);
select is(
    (select status from public.delivery_requests
     where id = 'd1000000-0000-4000-8000-000000000001'),
    'paid',
    'atomic completion marks the delivery paid'
);
select is(
    (select count(*)::integer from public.payment_notification_outbox
     where payment_event_id = (select id from atomic_webhook_test_event)),
    1,
    'atomic completion creates one durable Telegram notification'
);
select is(
    (public.complete_paystack_webhook_event(
        (select id from atomic_webhook_test_event),
        'atomic-reference-test',
        true,
        'paystack-transaction-atomic',
        'bank_transfer',
        '{"channel":"bank"}'::jsonb
    )->>'duplicate'),
    'true',
    'repeated completion is treated as a duplicate'
);
select is(
    (select count(*)::integer from public.payment_notification_outbox
     where payment_event_id = (select id from atomic_webhook_test_event)),
    1,
    'repeated completion cannot duplicate the notification'
);


select is(
    (select count(*)::integer
     from public.claim_payment_notification_outbox(10)),
    1,
    'worker claims the durable Telegram notification'
);
select is(
    (select status from public.payment_notification_outbox
     where payment_event_id = (select id from atomic_webhook_test_event)),
    'processing',
    'notification claim acquires a delivery lease'
);
select is(
    public.mark_payment_notification_sent((
        select id from public.payment_notification_outbox
        where payment_event_id = (select id from atomic_webhook_test_event)
    )),
    true,
    'successful Telegram delivery is recorded'
);
select is(
    (select status from public.payment_notification_outbox
     where payment_event_id = (select id from atomic_webhook_test_event)),
    'sent',
    'notification outbox records the sent state'
);


insert into public.delivery_requests (
    id, customer_telegram_id, pickup_location_id, pickup_location_name,
    pickup_location_category, dropoff_location_id, dropoff_location_name,
    dropoff_location_category, amount, currency, status
) values (
    'd2000000-0000-4000-8000-000000000002', 889900,
    'rollback-pickup', 'Rollback Pickup', 'other',
    'rollback-dropoff', 'Rollback Dropoff', 'other',
    900.00, 'NGN', 'pending_payment'
);

insert into public.payments (
    id, delivery_request_id, provider, provider_reference,
    amount, currency, status
) values (
    'a2000000-0000-4000-8000-000000000002',
    'd2000000-0000-4000-8000-000000000002',
    'paystack', 'atomic-rollback-reference', 900.00, 'NGN', 'pending'
);

create temporary table atomic_rollback_event as
select (public.enqueue_paystack_webhook_event(
    'paystack:test-atomic-rollback',
    'charge.success',
    'atomic-rollback-reference',
    '{"event":"charge.success","data":{"reference":"atomic-rollback-reference"}}'::jsonb
)->>'id')::uuid as id;

select is(
    (select count(*)::integer from public.claim_paystack_webhook_events(10)),
    1,
    'the second event is independently claimed'
);
select throws_ok(
    $test$select public.complete_paystack_webhook_event(
        (select id from atomic_rollback_event),
        'atomic-rollback-reference',
        true,
        'paystack-transaction-atomic',
        'card',
        '{"channel":"card"}'::jsonb
    )$test$,
    '23505',
    null,
    'a uniqueness failure aborts the entire atomic completion'
);
select is(
    (select processing_status from public.payment_events
     where id = (select id from atomic_rollback_event)),
    'processing',
    'failed completion does not mark the webhook event processed'
);
select is(
    (select status from public.payments
     where provider_reference = 'atomic-rollback-reference'),
    'pending',
    'failed completion rolls back the payment status update'
);
select is(
    (select status from public.delivery_requests
     where id = 'd2000000-0000-4000-8000-000000000002'),
    'pending_payment',
    'failed completion rolls back the delivery status update'
);
select is(
    (select count(*)::integer from public.payment_notification_outbox
     where payment_event_id = (select id from atomic_rollback_event)),
    0,
    'failed completion does not leave a partial notification'
);
select is(
    public.retry_paystack_webhook_event(
        (select id from atomic_rollback_event),
        'temporary verification/database failure'
    ),
    true,
    'failed event can be returned to the retry queue'
);
select is(
    (select processing_status from public.payment_events
     where id = (select id from atomic_rollback_event)),
    'received',
    'event retry restores the received state'
);
select is(
    (select attempts from public.payment_events
     where id = (select id from atomic_rollback_event)),
    1,
    'event retry retains its attempt count'
);

insert into public.payment_notification_outbox (
    payment_event_id, notification_type, telegram_chat_id, delivery_request_id
) values (
    (select id from atomic_rollback_event),
    'payment_success',
    889900,
    'd2000000-0000-4000-8000-000000000002'
);

select is(
    (select count(*)::integer
     from public.claim_payment_notification_outbox(10)),
    1,
    'the notification retry test row can be claimed'
);
select is(
    public.retry_payment_notification(
        (select id from public.payment_notification_outbox
         where payment_event_id = (select id from atomic_rollback_event)),
        'Telegram delivery temporarily unavailable'
    ),
    true,
    'failed Telegram delivery is scheduled for retry'
);
select is(
    (select status from public.payment_notification_outbox
     where payment_event_id = (select id from atomic_rollback_event)),
    'pending',
    'failed Telegram delivery returns to pending'
);
select is(
    (select attempts from public.payment_notification_outbox
     where payment_event_id = (select id from atomic_rollback_event)),
    1,
    'notification retry retains its attempt count'
);
select ok(
    (select next_attempt_at > now()
     from public.payment_notification_outbox
     where payment_event_id = (select id from atomic_rollback_event)),
    'notification retry uses a future backoff time'
);
select is(
    (select last_error from public.payment_notification_outbox
     where payment_event_id = (select id from atomic_rollback_event)),
    'Telegram delivery temporarily unavailable',
    'notification retry preserves the last error for operations'
);


update public.payment_events
   set processing_status = 'processing',
       attempts = 10,
       locked_until = now() - interval '1 second'
 where id = (select id from atomic_rollback_event);

select is(
    (select count(*)::integer from public.claim_paystack_webhook_events(10)),
    1,
    'an expired lease is reclaimed even after the normal attempt limit'
);
select is(
    (select attempts from public.payment_events
     where id = (select id from atomic_rollback_event)),
    11,
    'reclaimed event increments its attempt count'
);
select is(
    public.retry_paystack_webhook_event(
        (select id from atomic_rollback_event),
        'final event-processing attempt failed'
    ),
    true,
    'reclaimed event can be marked failed after a processing failure'
);
select is(
    (select processing_status from public.payment_events
     where id = (select id from atomic_rollback_event)),
    'failed',
    'event becomes terminal only after its final attempt fails'
);

update public.payment_notification_outbox
   set status = 'processing',
       attempts = 20,
       locked_until = now() - interval '1 second'
 where payment_event_id = (select id from atomic_rollback_event);

select is(
    (select count(*)::integer
     from public.claim_payment_notification_outbox(10)),
    1,
    'an expired notification lease is reclaimed after the retry limit'
);
select is(
    (select attempts from public.payment_notification_outbox
     where payment_event_id = (select id from atomic_rollback_event)),
    21,
    'reclaimed notification increments its delivery attempt count'
);
select is(
    public.retry_payment_notification(
        (select id from public.payment_notification_outbox
         where payment_event_id = (select id from atomic_rollback_event)),
        'final Telegram delivery attempt failed'
    ),
    true,
    'reclaimed notification can be marked failed after delivery failure'
);
select is(
    (select status from public.payment_notification_outbox
     where payment_event_id = (select id from atomic_rollback_event)),
    'failed',
    'notification becomes terminal only after its final delivery attempt fails'
);

select * from finish();

rollback;
