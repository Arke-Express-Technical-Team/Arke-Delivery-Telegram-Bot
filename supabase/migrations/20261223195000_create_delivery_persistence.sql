-- Durable delivery requests and payment records.
-- This migration is applied to the local Supabase stack during development.
-- Production deployment must be performed separately after review and approval.

create table if not exists public.delivery_requests (
    id uuid primary key default gen_random_uuid(),
    customer_telegram_id bigint not null,
    customer_telegram_username text,
    pickup_location_id text not null,
    pickup_location_name text not null,
    pickup_location_category text not null
        check (pickup_location_category in ('female_hall', 'male_hall', 'other')),
    dropoff_location_id text not null,
    dropoff_location_name text not null,
    dropoff_location_category text not null
        check (dropoff_location_category in ('female_hall', 'male_hall', 'other')),
    amount numeric(12, 2) not null check (amount > 0),
    currency text not null default 'NGN' check (currency = 'NGN'),
    status text not null default 'pending_payment'
        check (status in (
            'pending_payment',
            'paid',
            'accepted',
            'in_progress',
            'completed',
            'cancelled'
        )),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint delivery_requests_distinct_locations
        check (pickup_location_id <> dropoff_location_id)
);

create index if not exists delivery_requests_customer_created_idx
    on public.delivery_requests (customer_telegram_id, created_at desc);

create index if not exists delivery_requests_status_created_idx
    on public.delivery_requests (status, created_at desc);

create table if not exists public.payments (
    id uuid primary key default gen_random_uuid(),
    delivery_request_id uuid not null
        references public.delivery_requests (id) on delete restrict,
    provider text not null default 'paystack' check (provider = 'paystack'),
    provider_reference text not null unique,
    provider_transaction_id text,
    amount numeric(12, 2) not null check (amount > 0),
    currency text not null default 'NGN' check (currency = 'NGN'),
    payment_method text check (payment_method in ('card', 'bank_transfer')),
    status text not null default 'pending'
        check (status in (
            'pending',
            'success',
            'failed',
            'abandoned',
            'reversed',
            'initialization_failed'
        )),
    checkout_url text,
    provider_metadata jsonb not null default '{}'::jsonb,
    paid_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists payments_delivery_request_created_idx
    on public.payments (delivery_request_id, created_at desc);

create index if not exists payments_status_created_idx
    on public.payments (status, created_at desc);

create unique index if not exists payments_provider_transaction_unique_idx
    on public.payments (provider, provider_transaction_id)
    where provider_transaction_id is not null;

create table if not exists public.payment_events (
    id uuid primary key default gen_random_uuid(),
    payment_id uuid references public.payments (id) on delete set null,
    provider text not null default 'paystack' check (provider = 'paystack'),
    provider_event_id text,
    event_type text not null,
    payload jsonb not null default '{}'::jsonb,
    processing_status text not null default 'received'
        check (processing_status in ('received', 'processed', 'failed')),
    received_at timestamptz not null default now(),
    processed_at timestamptz
);

create unique index if not exists payment_events_provider_event_unique_idx
    on public.payment_events (provider, provider_event_id)
    where provider_event_id is not null;

create index if not exists payment_events_payment_received_idx
    on public.payment_events (payment_id, received_at desc);

-- The bot accesses these tables only from its trusted server process.
-- Never grant the service-role key to a Telegram client or other public client.
alter table public.delivery_requests enable row level security;
alter table public.payments enable row level security;
alter table public.payment_events enable row level security;

revoke all on table public.delivery_requests from anon, authenticated;
revoke all on table public.payments from anon, authenticated;
revoke all on table public.payment_events from anon, authenticated;

grant all on table public.delivery_requests to service_role;
grant all on table public.payments to service_role;
grant all on table public.payment_events to service_role;
