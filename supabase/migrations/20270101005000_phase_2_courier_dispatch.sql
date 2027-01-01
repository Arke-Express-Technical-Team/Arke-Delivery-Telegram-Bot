-- Phase 2: courier dispatch, fulfillment, customer confirmation, and exceptions.
-- Every state change, audit event, and corresponding notification is committed atomically.

create table if not exists public.delivery_operation_events (
    id uuid primary key default gen_random_uuid(),
    delivery_request_id uuid not null
        references public.delivery_requests(id) on delete restrict,
    event_type text not null check (event_type in (
        'courier_assigned',
        'courier_reassigned',
        'delivery_reported',
        'delivery_confirmed',
        'courier_unable_to_deliver',
        'customer_delivery_problem'
    )),
    actor_role text not null check (actor_role in ('admin', 'courier', 'customer')),
    actor_telegram_id bigint not null check (actor_telegram_id > 0),
    previous_courier_telegram_id bigint,
    new_courier_telegram_id bigint,
    reason text,
    idempotency_key text not null unique check (
        length(trim(idempotency_key)) between 1 and 128
    ),
    created_at timestamptz not null default now()
);

create index if not exists delivery_operation_events_request_created_idx
    on public.delivery_operation_events (delivery_request_id, created_at desc);

alter table public.delivery_operation_events enable row level security;
revoke all on table public.delivery_operation_events from public, anon, authenticated;
grant all on table public.delivery_operation_events to service_role;

alter table public.payment_notification_outbox
    add column if not exists delivery_event_id uuid
        references public.delivery_operation_events(id) on delete restrict,
    add column if not exists notification_payload jsonb not null default '{}'::jsonb;

alter table public.payment_notification_outbox
    drop constraint if exists payment_notification_outbox_notification_type_check;

alter table public.payment_notification_outbox
    add constraint payment_notification_outbox_notification_type_check
    check (notification_type in (
        'payment_success',
        'admin_paid_request',
        'delivery_accepted',
        'delivery_dispatched_customer',
        'delivery_assigned_courier',
        'delivery_reassigned_courier',
        'delivery_reported_customer',
        'delivery_completed_customer',
        'delivery_completed_courier',
        'delivery_completed_admin',
        'courier_unable_to_deliver_admin',
        'customer_delivery_problem_admin'
    ));

create unique index if not exists payment_notification_outbox_delivery_event_unique
    on public.payment_notification_outbox (
        delivery_event_id, notification_type, telegram_chat_id
    )
    where delivery_event_id is not null;

create index if not exists delivery_requests_dispatch_status_created_idx
    on public.delivery_requests (status, created_at desc, id desc);

create index if not exists delivery_requests_courier_status_created_idx
    on public.delivery_requests (
        assigned_courier_telegram_id, status, created_at desc, id desc
    );

create or replace function public.get_admin_dispatch_delivery_request(p_request_id uuid)
returns jsonb
language sql
stable
security definer
set search_path = pg_catalog, public, pg_temp
as $$
    select jsonb_build_object(
        'id', request.id,
        'reference_code', request.reference_code,
        'customer_telegram_id', request.customer_telegram_id,
        'customer_telegram_username', request.customer_telegram_username,
        'pickup_location_id', request.pickup_location_id,
        'pickup_location_name', request.pickup_location_name,
        'pickup_location_category', request.pickup_location_category,
        'dropoff_location_id', request.dropoff_location_id,
        'dropoff_location_name', request.dropoff_location_name,
        'dropoff_location_category', request.dropoff_location_category,
        'amount', request.amount,
        'currency', request.currency,
        'status', request.status,
        'payment_status', coalesce(latest_payment.status, 'pending'),
        'created_at', request.created_at,
        'accepted_at', request.accepted_at,
        'assigned_courier_telegram_id', request.assigned_courier_telegram_id,
        'assigned_at', request.assigned_at,
        'in_progress_at', request.in_progress_at,
        'delivery_reported_at', request.delivery_reported_at,
        'completed_at', request.completed_at
    )
    from public.delivery_requests as request
    left join lateral (
        select payment.status
        from public.payments as payment
        where payment.delivery_request_id = request.id
        order by payment.created_at desc, payment.id desc
        limit 1
    ) as latest_payment on true
    where request.id = p_request_id;
$$;

create or replace function public.list_admin_dispatch_requests(
    p_request_group text,
    p_limit integer default 5,
    p_offset integer default 0
)
returns jsonb
language plpgsql
stable
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_total integer;
    v_requests jsonb;
begin
    if p_request_group not in ('accepted', 'in_progress') then
        raise exception 'A valid dispatch request group is required';
    end if;

    select count(*)::integer
      into v_total
      from public.delivery_requests as request
     where (p_request_group = 'accepted' and request.status = 'accepted')
        or (p_request_group = 'in_progress' and request.status in ('in_progress', 'awaiting_customer_confirmation'));

    select coalesce(
        jsonb_agg(public.get_admin_dispatch_delivery_request(page.id)
                  order by page.created_at desc, page.id desc),
        '[]'::jsonb
    )
      into v_requests
      from (
          select request.id, request.created_at
          from public.delivery_requests as request
          where (p_request_group = 'accepted' and request.status = 'accepted')
            or (p_request_group = 'in_progress' and request.status in ('in_progress', 'awaiting_customer_confirmation'))
          order by request.created_at desc, request.id desc
          limit greatest(1, least(coalesce(p_limit, 5), 20))
          offset greatest(coalesce(p_offset, 0), 0)
      ) as page;

    return jsonb_build_object('total', v_total, 'requests', v_requests);
end;
$$;

create or replace function public.get_admin_dispatch_request(
    p_request_id uuid,
    p_request_group text
)
returns jsonb
language sql
stable
security definer
set search_path = pg_catalog, public, pg_temp
as $$
    select case
        when (
            (p_request_group = 'accepted' and request.status = 'accepted')
            or (p_request_group = 'in_progress' and request.status in ('in_progress', 'awaiting_customer_confirmation'))
         )
         and p_request_group in ('accepted', 'in_progress')
        then public.get_admin_dispatch_delivery_request(request.id)
        else null
    end
    from public.delivery_requests as request
    where request.id = p_request_id;
$$;

create or replace function public.list_courier_delivery_requests(
    p_courier_telegram_id bigint,
    p_request_group text,
    p_limit integer default 5,
    p_offset integer default 0
)
returns jsonb
language plpgsql
stable
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_total integer;
    v_requests jsonb;
begin
    if p_courier_telegram_id is null or p_courier_telegram_id <= 0 then
        raise exception 'A valid courier Telegram ID is required';
    end if;
    if p_request_group not in ('active', 'history') then
        raise exception 'A valid courier delivery group is required';
    end if;

    select count(*)::integer
      into v_total
      from public.delivery_requests as request
     where request.assigned_courier_telegram_id = p_courier_telegram_id
       and (
           (p_request_group = 'active'
             and request.status in ('in_progress', 'awaiting_customer_confirmation'))
           or (p_request_group = 'history' and request.status = 'completed')
       );

    select coalesce(
        jsonb_agg(to_jsonb(page) order by page.created_at desc, page.id desc),
        '[]'::jsonb
    )
      into v_requests
      from (
          select request.id,
                 request.reference_code,
                 request.pickup_location_id,
                 request.pickup_location_name,
                 request.pickup_location_category,
                 request.dropoff_location_id,
                 request.dropoff_location_name,
                 request.dropoff_location_category,
                 request.amount,
                 request.currency,
                 request.status,
                 request.created_at,
                 request.assigned_at,
                 request.in_progress_at,
                 request.delivery_reported_at,
                 request.completed_at
          from public.delivery_requests as request
          where request.assigned_courier_telegram_id = p_courier_telegram_id
            and (
                (p_request_group = 'active'
                  and request.status in ('in_progress', 'awaiting_customer_confirmation'))
                or (p_request_group = 'history' and request.status = 'completed')
            )
          order by request.created_at desc, request.id desc
          limit greatest(1, least(coalesce(p_limit, 5), 20))
          offset greatest(coalesce(p_offset, 0), 0)
      ) as page;

    return jsonb_build_object('total', v_total, 'requests', v_requests);
end;
$$;

create or replace function public.get_courier_delivery_request(
    p_request_id uuid,
    p_courier_telegram_id bigint
)
returns jsonb
language sql
stable
security definer
set search_path = pg_catalog, public, pg_temp
as $$
    select jsonb_build_object(
        'id', request.id,
        'reference_code', request.reference_code,
        'pickup_location_id', request.pickup_location_id,
        'pickup_location_name', request.pickup_location_name,
        'pickup_location_category', request.pickup_location_category,
        'dropoff_location_id', request.dropoff_location_id,
        'dropoff_location_name', request.dropoff_location_name,
        'dropoff_location_category', request.dropoff_location_category,
        'amount', request.amount,
        'currency', request.currency,
        'status', request.status,
        'created_at', request.created_at,
        'assigned_at', request.assigned_at,
        'in_progress_at', request.in_progress_at,
        'delivery_reported_at', request.delivery_reported_at,
        'completed_at', request.completed_at
    )
    from public.delivery_requests as request
    where request.id = p_request_id
      and request.assigned_courier_telegram_id = p_courier_telegram_id
      and request.status in ('in_progress', 'awaiting_customer_confirmation', 'completed');
$$;

create or replace function public.assign_courier_to_delivery_request(
    p_request_id uuid,
    p_admin_telegram_user_id bigint,
    p_courier_telegram_user_id bigint,
    p_idempotency_key text
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_request public.delivery_requests%rowtype;
    v_event public.delivery_operation_events%rowtype;
begin
    if p_admin_telegram_user_id is null or p_admin_telegram_user_id <= 0
       or p_courier_telegram_user_id is null or p_courier_telegram_user_id <= 0
       or p_idempotency_key is null
       or length(trim(p_idempotency_key)) not between 1 and 128 then
        raise exception 'Invalid courier assignment details';
    end if;

    select * into v_event
    from public.delivery_operation_events
    where idempotency_key = p_idempotency_key;
    if found then
        if v_event.delivery_request_id <> p_request_id
           or v_event.actor_telegram_id <> p_admin_telegram_user_id
           or v_event.event_type <> 'courier_assigned'
           or v_event.new_courier_telegram_id <> p_courier_telegram_user_id then
            raise exception 'Idempotency key was reused for another operation';
        end if;
        return public.get_admin_dispatch_delivery_request(p_request_id);
    end if;

    update public.delivery_requests as request
       set assigned_courier_telegram_id = p_courier_telegram_user_id,
           assigned_at = now(),
           status = 'in_progress',
           updated_at = now()
     where request.id = p_request_id
       and request.status = 'accepted'
       and request.assigned_courier_telegram_id is null
       and request.assigned_at is null
    returning request.* into v_request;

    if not found then
        select * into v_request
        from public.delivery_requests as request
        where request.id = p_request_id
          and request.status = 'in_progress'
          and request.assigned_courier_telegram_id = p_courier_telegram_user_id;
        if found then
            return public.get_admin_dispatch_delivery_request(v_request.id);
        end if;
        return null;
    end if;

    insert into public.delivery_operation_events (
        delivery_request_id, event_type, actor_role, actor_telegram_id,
        new_courier_telegram_id, idempotency_key
    ) values (
        v_request.id, 'courier_assigned', 'admin', p_admin_telegram_user_id,
        p_courier_telegram_user_id, p_idempotency_key
    ) returning * into v_event;

    insert into public.payment_notification_outbox (
        payment_event_id, delivery_event_id, notification_type,
        telegram_chat_id, delivery_request_id, notification_payload
    ) values
    (
        null, v_event.id, 'delivery_dispatched_customer',
        v_request.customer_telegram_id, v_request.id, '{}'::jsonb
    ),
    (
        null, v_event.id, 'delivery_assigned_courier',
        p_courier_telegram_user_id, v_request.id, '{}'::jsonb
    );

    return public.get_admin_dispatch_delivery_request(v_request.id);
end;
$$;

create or replace function public.reassign_delivery_request_courier(
    p_request_id uuid,
    p_admin_telegram_user_id bigint,
    p_expected_courier_telegram_user_id bigint,
    p_new_courier_telegram_user_id bigint,
    p_reason text,
    p_idempotency_key text
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_request public.delivery_requests%rowtype;
    v_event public.delivery_operation_events%rowtype;
begin
    if p_admin_telegram_user_id is null or p_admin_telegram_user_id <= 0
       or p_expected_courier_telegram_user_id is null or p_expected_courier_telegram_user_id <= 0
       or p_new_courier_telegram_user_id is null or p_new_courier_telegram_user_id <= 0
       or p_new_courier_telegram_user_id = p_expected_courier_telegram_user_id
       or p_reason is null or length(trim(p_reason)) not between 3 and 500
       or p_idempotency_key is null
       or length(trim(p_idempotency_key)) not between 1 and 128 then
        raise exception 'Invalid courier reassignment details';
    end if;

    select * into v_event
    from public.delivery_operation_events
    where idempotency_key = p_idempotency_key;
    if found then
        if v_event.delivery_request_id <> p_request_id
           or v_event.actor_telegram_id <> p_admin_telegram_user_id
           or v_event.event_type <> 'courier_reassigned'
           or v_event.new_courier_telegram_id <> p_new_courier_telegram_user_id then
            raise exception 'Idempotency key was reused for another operation';
        end if;
        return public.get_admin_dispatch_delivery_request(p_request_id);
    end if;

    update public.delivery_requests as request
       set assigned_courier_telegram_id = p_new_courier_telegram_user_id,
           assigned_at = now(),
           updated_at = now()
     where request.id = p_request_id
       and request.status = 'in_progress'
       and request.assigned_courier_telegram_id = p_expected_courier_telegram_user_id
    returning request.* into v_request;

    if not found then
        return null;
    end if;

    insert into public.delivery_operation_events (
        delivery_request_id, event_type, actor_role, actor_telegram_id,
        previous_courier_telegram_id, new_courier_telegram_id, reason, idempotency_key
    ) values (
        v_request.id, 'courier_reassigned', 'admin', p_admin_telegram_user_id,
        p_expected_courier_telegram_user_id, p_new_courier_telegram_user_id,
        trim(p_reason), p_idempotency_key
    ) returning * into v_event;

    insert into public.payment_notification_outbox (
        payment_event_id, delivery_event_id, notification_type,
        telegram_chat_id, delivery_request_id, notification_payload
    ) values
    (
        null, v_event.id, 'delivery_reassigned_courier',
        p_expected_courier_telegram_user_id, v_request.id,
        jsonb_build_object('reason', trim(p_reason), 'role', 'previous')
    ),
    (
        null, v_event.id, 'delivery_assigned_courier',
        p_new_courier_telegram_user_id, v_request.id,
        jsonb_build_object('reason', trim(p_reason), 'role', 'new')
    );

    return public.get_admin_dispatch_delivery_request(v_request.id);
end;
$$;

create or replace function public.report_delivery_to_customer(
    p_request_id uuid,
    p_courier_telegram_id bigint,
    p_idempotency_key text
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_request public.delivery_requests%rowtype;
    v_event public.delivery_operation_events%rowtype;
begin
    if p_courier_telegram_id is null or p_courier_telegram_id <= 0
       or p_idempotency_key is null
       or length(trim(p_idempotency_key)) not between 1 and 128 then
        raise exception 'Invalid courier delivery report details';
    end if;

    select * into v_event
    from public.delivery_operation_events
    where idempotency_key = p_idempotency_key;
    if found then
        if v_event.delivery_request_id <> p_request_id
           or v_event.actor_telegram_id <> p_courier_telegram_id
           or v_event.event_type <> 'delivery_reported' then
            raise exception 'Idempotency key was reused for another operation';
        end if;
        return public.get_courier_delivery_request(p_request_id, p_courier_telegram_id);
    end if;

    update public.delivery_requests as request
       set status = 'awaiting_customer_confirmation',
           updated_at = now()
     where request.id = p_request_id
       and request.assigned_courier_telegram_id = p_courier_telegram_id
       and request.status = 'in_progress'
    returning request.* into v_request;

    if not found then
        select * into v_request
        from public.delivery_requests as request
        where request.id = p_request_id
          and request.assigned_courier_telegram_id = p_courier_telegram_id
          and request.status = 'awaiting_customer_confirmation';
        if found then
            return public.get_courier_delivery_request(p_request_id, p_courier_telegram_id);
        end if;
        return null;
    end if;

    insert into public.delivery_operation_events (
        delivery_request_id, event_type, actor_role, actor_telegram_id,
        previous_courier_telegram_id, new_courier_telegram_id, idempotency_key
    ) values (
        v_request.id, 'delivery_reported', 'courier', p_courier_telegram_id,
        p_courier_telegram_id, p_courier_telegram_id, p_idempotency_key
    ) returning * into v_event;

    insert into public.payment_notification_outbox (
        payment_event_id, delivery_event_id, notification_type,
        telegram_chat_id, delivery_request_id
    ) values (
        null, v_event.id, 'delivery_reported_customer',
        v_request.customer_telegram_id, v_request.id
    );

    return public.get_courier_delivery_request(v_request.id, p_courier_telegram_id);
end;
$$;

create or replace function public.confirm_delivery_receipt(
    p_request_id uuid,
    p_customer_telegram_id bigint,
    p_admin_telegram_user_ids bigint[],
    p_idempotency_key text
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_request public.delivery_requests%rowtype;
    v_event public.delivery_operation_events%rowtype;
    v_admin_id bigint;
begin
    if p_customer_telegram_id is null or p_customer_telegram_id <= 0
       or p_idempotency_key is null
       or length(trim(p_idempotency_key)) not between 1 and 128 then
        raise exception 'Invalid customer delivery confirmation details';
    end if;

    select * into v_event
    from public.delivery_operation_events
    where idempotency_key = p_idempotency_key;
    if found then
        if v_event.delivery_request_id <> p_request_id
           or v_event.actor_telegram_id <> p_customer_telegram_id
           or v_event.event_type <> 'delivery_confirmed' then
            raise exception 'Idempotency key was reused for another operation';
        end if;
        return public.get_customer_delivery_request(p_request_id, p_customer_telegram_id);
    end if;

    update public.delivery_requests as request
       set status = 'completed',
           updated_at = now()
     where request.id = p_request_id
       and request.customer_telegram_id = p_customer_telegram_id
       and request.status = 'awaiting_customer_confirmation'
    returning request.* into v_request;

    if not found then
        select * into v_request
        from public.delivery_requests as request
        where request.id = p_request_id
          and request.customer_telegram_id = p_customer_telegram_id
          and request.status = 'completed';
        if found then
            return public.get_customer_delivery_request(p_request_id, p_customer_telegram_id);
        end if;
        return null;
    end if;

    insert into public.delivery_operation_events (
        delivery_request_id, event_type, actor_role, actor_telegram_id,
        previous_courier_telegram_id, new_courier_telegram_id, idempotency_key
    ) values (
        v_request.id, 'delivery_confirmed', 'customer', p_customer_telegram_id,
        v_request.assigned_courier_telegram_id, v_request.assigned_courier_telegram_id,
        p_idempotency_key
    ) returning * into v_event;

    insert into public.payment_notification_outbox (
        payment_event_id, delivery_event_id, notification_type,
        telegram_chat_id, delivery_request_id
    ) values
    (
        null, v_event.id, 'delivery_completed_customer',
        p_customer_telegram_id, v_request.id
    ),
    (
        null, v_event.id, 'delivery_completed_courier',
        v_request.assigned_courier_telegram_id, v_request.id
    );

    for v_admin_id in
        select distinct administrator.telegram_id
        from unnest(coalesce(p_admin_telegram_user_ids, '{}'::bigint[])) as administrator(telegram_id)
        where administrator.telegram_id > 0
    loop
        insert into public.payment_notification_outbox (
            payment_event_id, delivery_event_id, notification_type,
            telegram_chat_id, delivery_request_id
        ) values (
            null, v_event.id, 'delivery_completed_admin',
            v_admin_id, v_request.id
        ) on conflict do nothing;
    end loop;

    return public.get_customer_delivery_request(v_request.id, p_customer_telegram_id);
end;
$$;

create or replace function public.report_courier_unable_to_deliver(
    p_request_id uuid,
    p_courier_telegram_id bigint,
    p_reason text,
    p_admin_telegram_user_ids bigint[],
    p_idempotency_key text
)
returns boolean
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_request public.delivery_requests%rowtype;
    v_event public.delivery_operation_events%rowtype;
    v_admin_id bigint;
begin
    if p_courier_telegram_id is null or p_courier_telegram_id <= 0
       or p_reason is null or length(trim(p_reason)) not between 3 and 500
       or p_idempotency_key is null
       or length(trim(p_idempotency_key)) not between 1 and 128 then
        raise exception 'Invalid courier exception details';
    end if;

    select * into v_event
    from public.delivery_operation_events
    where idempotency_key = p_idempotency_key;
    if found then
        if v_event.delivery_request_id <> p_request_id
           or v_event.actor_telegram_id <> p_courier_telegram_id
           or v_event.event_type <> 'courier_unable_to_deliver' then
            raise exception 'Idempotency key was reused for another operation';
        end if;
        return true;
    end if;

    select * into v_request
    from public.delivery_requests
    where id = p_request_id
      and assigned_courier_telegram_id = p_courier_telegram_id
      and status = 'in_progress'
    for update;
    if not found then
        return false;
    end if;

    insert into public.delivery_operation_events (
        delivery_request_id, event_type, actor_role, actor_telegram_id,
        previous_courier_telegram_id, new_courier_telegram_id, reason, idempotency_key
    ) values (
        v_request.id, 'courier_unable_to_deliver', 'courier', p_courier_telegram_id,
        p_courier_telegram_id, p_courier_telegram_id, trim(p_reason), p_idempotency_key
    ) returning * into v_event;

    for v_admin_id in
        select distinct administrator.telegram_id
        from unnest(coalesce(p_admin_telegram_user_ids, '{}'::bigint[])) as administrator(telegram_id)
        where administrator.telegram_id > 0
    loop
        insert into public.payment_notification_outbox (
            payment_event_id, delivery_event_id, notification_type,
            telegram_chat_id, delivery_request_id, notification_payload
        ) values (
            null, v_event.id, 'courier_unable_to_deliver_admin',
            v_admin_id, v_request.id, jsonb_build_object('reason', trim(p_reason), 'courier_id', p_courier_telegram_id)
        ) on conflict do nothing;
    end loop;

    return true;
end;
$$;

create or replace function public.report_customer_delivery_problem(
    p_request_id uuid,
    p_customer_telegram_id bigint,
    p_reason text,
    p_admin_telegram_user_ids bigint[],
    p_idempotency_key text
)
returns boolean
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_request public.delivery_requests%rowtype;
    v_event public.delivery_operation_events%rowtype;
    v_admin_id bigint;
begin
    if p_customer_telegram_id is null or p_customer_telegram_id <= 0
       or p_reason is null or length(trim(p_reason)) not between 3 and 500
       or p_idempotency_key is null
       or length(trim(p_idempotency_key)) not between 1 and 128 then
        raise exception 'Invalid customer problem details';
    end if;

    select * into v_event
    from public.delivery_operation_events
    where idempotency_key = p_idempotency_key;
    if found then
        if v_event.delivery_request_id <> p_request_id
           or v_event.actor_telegram_id <> p_customer_telegram_id
           or v_event.event_type <> 'customer_delivery_problem' then
            raise exception 'Idempotency key was reused for another operation';
        end if;
        return true;
    end if;

    select * into v_request
    from public.delivery_requests
    where id = p_request_id
      and customer_telegram_id = p_customer_telegram_id
      and status = 'awaiting_customer_confirmation'
    for update;
    if not found then
        return false;
    end if;

    insert into public.delivery_operation_events (
        delivery_request_id, event_type, actor_role, actor_telegram_id,
        previous_courier_telegram_id, new_courier_telegram_id, reason, idempotency_key
    ) values (
        v_request.id, 'customer_delivery_problem', 'customer', p_customer_telegram_id,
        v_request.assigned_courier_telegram_id, v_request.assigned_courier_telegram_id,
        trim(p_reason), p_idempotency_key
    ) returning * into v_event;

    for v_admin_id in
        select distinct administrator.telegram_id
        from unnest(coalesce(p_admin_telegram_user_ids, '{}'::bigint[])) as administrator(telegram_id)
        where administrator.telegram_id > 0
    loop
        insert into public.payment_notification_outbox (
            payment_event_id, delivery_event_id, notification_type,
            telegram_chat_id, delivery_request_id, notification_payload
        ) values (
            null, v_event.id, 'customer_delivery_problem_admin',
            v_admin_id, v_request.id, jsonb_build_object('reason', trim(p_reason))
        ) on conflict do nothing;
    end loop;

    return true;
end;
$$;

revoke all on function public.get_admin_dispatch_delivery_request(uuid)
    from public, anon, authenticated;
revoke all on function public.list_admin_dispatch_requests(text, integer, integer)
    from public, anon, authenticated;
revoke all on function public.get_admin_dispatch_request(uuid, text)
    from public, anon, authenticated;
revoke all on function public.list_courier_delivery_requests(bigint, text, integer, integer)
    from public, anon, authenticated;
revoke all on function public.get_courier_delivery_request(uuid, bigint)
    from public, anon, authenticated;
revoke all on function public.assign_courier_to_delivery_request(uuid, bigint, bigint, text)
    from public, anon, authenticated;
revoke all on function public.reassign_delivery_request_courier(uuid, bigint, bigint, bigint, text, text)
    from public, anon, authenticated;
revoke all on function public.report_delivery_to_customer(uuid, bigint, text)
    from public, anon, authenticated;
revoke all on function public.confirm_delivery_receipt(uuid, bigint, bigint[], text)
    from public, anon, authenticated;
revoke all on function public.report_courier_unable_to_deliver(uuid, bigint, text, bigint[], text)
    from public, anon, authenticated;
revoke all on function public.report_customer_delivery_problem(uuid, bigint, text, bigint[], text)
    from public, anon, authenticated;

grant execute on function public.get_admin_dispatch_delivery_request(uuid)
    to service_role;
grant execute on function public.list_admin_dispatch_requests(text, integer, integer)
    to service_role;
grant execute on function public.get_admin_dispatch_request(uuid, text)
    to service_role;
grant execute on function public.list_courier_delivery_requests(bigint, text, integer, integer)
    to service_role;
grant execute on function public.get_courier_delivery_request(uuid, bigint)
    to service_role;
grant execute on function public.assign_courier_to_delivery_request(uuid, bigint, bigint, text)
    to service_role;
grant execute on function public.reassign_delivery_request_courier(uuid, bigint, bigint, bigint, text, text)
    to service_role;
grant execute on function public.report_delivery_to_customer(uuid, bigint, text)
    to service_role;
grant execute on function public.confirm_delivery_receipt(uuid, bigint, bigint[], text)
    to service_role;
grant execute on function public.report_courier_unable_to_deliver(uuid, bigint, text, bigint[], text)
    to service_role;
grant execute on function public.report_customer_delivery_problem(uuid, bigint, text, bigint[], text)
    to service_role;
