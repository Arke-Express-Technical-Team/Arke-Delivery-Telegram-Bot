begin;

select plan(13);

select has_table('public', 'delivery_requests', 'delivery requests table exists');
select has_table('public', 'payments', 'payments table exists');
select has_table('public', 'payment_events', 'payment events table exists');

select has_column('public', 'delivery_requests', 'customer_telegram_id', 'customer Telegram ID is persisted');
select has_column('public', 'delivery_requests', 'amount', 'delivery amount is persisted as a decimal column');
select ok(
    (select column_default like '%pending_payment%'
     from information_schema.columns
     where table_schema = 'public' and table_name = 'delivery_requests' and column_name = 'status'),
    'new delivery requests await payment'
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
    has_table_privilege('service_role', 'public.payment_events', 'INSERT'),
    'service role can insert payment events'
);

select * from finish();

rollback;
