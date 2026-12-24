begin;

select plan(23);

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

select * from finish();

rollback;
