-- Durable Paystack webhook intake, atomic completion, and Telegram notification outbox.
-- The database functions are the transaction boundary for concurrent webhook workers.

alter table public.payment_events
    drop constraint if exists payment_events_processing_status_check;

alter table public.payment_events
    add constraint payment_events_processing_status_check
    check (processing_status in ('received', 'processing', 'processed', 'failed'));

alter table public.payment_events
    add column if not exists attempts integer not null default 0 check (attempts >= 0),
    add column if not exists next_attempt_at timestamptz not null default now(),
    add column if not exists locked_until timestamptz,
    add column if not exists last_error text;

create index if not exists payment_events_queue_idx
    on public.payment_events (next_attempt_at, received_at)
    where processing_status in ('received', 'processing');

create table if not exists public.payment_notification_outbox (
    id uuid primary key default gen_random_uuid(),
    payment_event_id uuid not null
        references public.payment_events (id) on delete restrict,
    notification_type text not null check (notification_type = 'payment_success'),
    telegram_chat_id bigint not null,
    delivery_request_id uuid not null
        references public.delivery_requests (id) on delete restrict,
    status text not null default 'pending'
        check (status in ('pending', 'processing', 'sent', 'failed')),
    attempts integer not null default 0 check (attempts >= 0),
    next_attempt_at timestamptz not null default now(),
    locked_until timestamptz,
    last_error text,
    sent_at timestamptz,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint payment_notification_outbox_event_type_unique
        unique (payment_event_id, notification_type)
);

create index if not exists payment_notification_outbox_queue_idx
    on public.payment_notification_outbox (next_attempt_at, created_at)
    where status in ('pending', 'processing');

alter table public.payment_notification_outbox enable row level security;
revoke all on table public.payment_notification_outbox from anon, authenticated;
grant all on table public.payment_notification_outbox to service_role;

create or replace function public.enqueue_paystack_webhook_event(
    p_provider_event_id text,
    p_event_type text,
    p_payment_reference text,
    p_payload jsonb
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_event_id uuid;
    v_inserted boolean := false;
begin
    if p_provider_event_id is null or length(trim(p_provider_event_id)) = 0
       or p_event_type is null or length(trim(p_event_type)) = 0
       or p_payload is null or jsonb_typeof(p_payload) <> 'object' then
        raise exception 'Invalid Paystack event envelope';
    end if;

    insert into public.payment_events (
        payment_id, provider, provider_event_id, event_type, payload, processing_status
    )
    values (
        (select id from public.payments
         where provider = 'paystack' and provider_reference = p_payment_reference),
        'paystack', p_provider_event_id, p_event_type, p_payload, 'received'
    )
    on conflict (provider, provider_event_id)
        where provider_event_id is not null
    do nothing
    returning id into v_event_id;

    v_inserted := v_event_id is not null;
    if v_event_id is null then
        select id into v_event_id
        from public.payment_events
        where provider = 'paystack'
          and provider_event_id = p_provider_event_id;
    end if;

    return jsonb_build_object(
        'id', v_event_id,
        'duplicate', not v_inserted
    );
end;
$$;

create or replace function public.claim_paystack_webhook_events(p_limit integer default 10)
returns setof public.payment_events
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
begin
    return query
    with candidates as (
        select id
        from public.payment_events
        where attempts < 10
          and (
              (processing_status = 'received' and next_attempt_at <= now())
              or (processing_status = 'processing' and locked_until < now())
          )
        order by received_at, id
        for update skip locked
        limit greatest(1, least(coalesce(p_limit, 10), 100))
    )
    update public.payment_events as event
       set processing_status = 'processing',
           attempts = event.attempts + 1,
           locked_until = now() + interval '2 minutes',
           last_error = null
      from candidates
     where event.id = candidates.id
    returning event.*;
end;
$$;

create or replace function public.complete_paystack_webhook_event(
    p_event_id uuid,
    p_payment_reference text,
    p_successful boolean,
    p_provider_transaction_id text default null,
    p_payment_method text default null,
    p_provider_metadata jsonb default '{}'::jsonb
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_event public.payment_events%rowtype;
    v_payment public.payments%rowtype;
    v_payment_found boolean := false;
    v_delivery_chat_id bigint;
    v_delivery_updated boolean := false;
    v_notification_id uuid;
begin
    select * into v_event
    from public.payment_events
    where id = p_event_id
    for update;

    if not found then
        raise exception 'Paystack webhook event does not exist';
    end if;

    if v_event.processing_status = 'processed' then
        return jsonb_build_object('duplicate', true);
    end if;

    if v_event.processing_status <> 'processing' then
        raise exception 'Paystack webhook event is not leased for processing';
    end if;

    if p_payment_reference is not null then
        select * into v_payment
        from public.payments
        where provider = 'paystack'
          and provider_reference = p_payment_reference
        for update;
        v_payment_found := found;
    end if;

    if p_successful and v_payment_found then
        update public.payments
           set status = 'success',
               provider_transaction_id = coalesce(
                   p_provider_transaction_id, provider_transaction_id
               ),
               payment_method = case
                   when p_payment_method in ('card', 'bank_transfer')
                   then p_payment_method
                   else payment_method
               end,
               provider_metadata = provider_metadata || coalesce(p_provider_metadata, '{}'::jsonb),
               paid_at = coalesce(paid_at, now()),
               updated_at = now()
         where id = v_payment.id;

        update public.delivery_requests
           set status = 'paid',
               updated_at = now()
         where id = v_payment.delivery_request_id
           and status = 'pending_payment'
        returning customer_telegram_id into v_delivery_chat_id;

        v_delivery_updated := found;
        if v_delivery_updated and v_delivery_chat_id is not null then
            insert into public.payment_notification_outbox (
                payment_event_id,
                notification_type,
                telegram_chat_id,
                delivery_request_id
            )
            values (
                p_event_id,
                'payment_success',
                v_delivery_chat_id,
                v_payment.delivery_request_id
            )
            on conflict (payment_event_id, notification_type) do nothing
            returning id into v_notification_id;
        end if;
    end if;

    update public.payment_events
       set payment_id = case when v_payment_found then v_payment.id else payment_id end,
           processing_status = 'processed',
           processed_at = now(),
           locked_until = null,
           last_error = null
     where id = p_event_id;

    return jsonb_build_object(
        'duplicate', false,
        'delivery_request_paid', v_delivery_updated,
        'notification_id', v_notification_id
    );
end;
$$;

create or replace function public.retry_paystack_webhook_event(
    p_event_id uuid,
    p_error text
)
returns boolean
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
begin
    update public.payment_events
       set processing_status = case when attempts >= 10 then 'failed' else 'received' end,
           next_attempt_at = now() + least(
               interval '15 minutes',
               interval '5 seconds' * power(2, greatest(attempts - 1, 0))::double precision
           ),
           locked_until = null,
           last_error = left(coalesce(p_error, 'Unknown processing error'), 1000)
     where id = p_event_id
       and processing_status = 'processing';
    return found;
end;
$$;

create or replace function public.claim_payment_notification_outbox(p_limit integer default 20)
returns setof public.payment_notification_outbox
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
begin
    return query
    with candidates as (
        select id
        from public.payment_notification_outbox
        where attempts < 20
          and (
              (status = 'pending' and next_attempt_at <= now())
              or (status = 'processing' and locked_until < now())
          )
        order by created_at, id
        for update skip locked
        limit greatest(1, least(coalesce(p_limit, 20), 100))
    )
    update public.payment_notification_outbox as notification
       set status = 'processing',
           attempts = notification.attempts + 1,
           locked_until = now() + interval '2 minutes',
           updated_at = now(),
           last_error = null
      from candidates
     where notification.id = candidates.id
    returning notification.*;
end;
$$;

create or replace function public.mark_payment_notification_sent(p_notification_id uuid)
returns boolean
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
begin
    update public.payment_notification_outbox
       set status = 'sent',
           sent_at = now(),
           locked_until = null,
           updated_at = now(),
           last_error = null
     where id = p_notification_id
       and status = 'processing';
    return found;
end;
$$;

create or replace function public.retry_payment_notification(
    p_notification_id uuid,
    p_error text
)
returns boolean
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
begin
    update public.payment_notification_outbox
       set status = case when attempts >= 20 then 'failed' else 'pending' end,
           next_attempt_at = now() + least(
               interval '1 hour',
               interval '10 seconds' * power(2, greatest(attempts - 1, 0))
           ),
           locked_until = null,
           updated_at = now(),
           last_error = left(coalesce(p_error, 'Unknown notification error'), 1000)
     where id = p_notification_id
       and status = 'processing';
    return found;
end;
$$;

revoke all on function public.enqueue_paystack_webhook_event(text, text, text, jsonb)
    from public, anon, authenticated;
revoke all on function public.claim_paystack_webhook_events(integer)
    from public, anon, authenticated;
revoke all on function public.complete_paystack_webhook_event(uuid, text, boolean, text, text, jsonb)
    from public, anon, authenticated;
revoke all on function public.retry_paystack_webhook_event(uuid, text)
    from public, anon, authenticated;
revoke all on function public.claim_payment_notification_outbox(integer)
    from public, anon, authenticated;
revoke all on function public.mark_payment_notification_sent(uuid)
    from public, anon, authenticated;
revoke all on function public.retry_payment_notification(uuid, text)
    from public, anon, authenticated;

grant execute on function public.enqueue_paystack_webhook_event(text, text, text, jsonb)
    to service_role;
grant execute on function public.claim_paystack_webhook_events(integer)
    to service_role;
grant execute on function public.complete_paystack_webhook_event(uuid, text, boolean, text, text, jsonb)
    to service_role;
grant execute on function public.retry_paystack_webhook_event(uuid, text)
    to service_role;
grant execute on function public.claim_payment_notification_outbox(integer)
    to service_role;
grant execute on function public.mark_payment_notification_sent(uuid)
    to service_role;
grant execute on function public.retry_payment_notification(uuid, text)
    to service_role;
