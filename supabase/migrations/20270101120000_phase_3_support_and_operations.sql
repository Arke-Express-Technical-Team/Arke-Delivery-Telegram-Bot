-- Phase 3: support issue tracking, operational visibility, overdue reminders,
-- and single-active-checkout protection. All writes remain inside server-only RPCs.

alter table public.delivery_operation_events
    drop constraint if exists delivery_operation_events_event_type_check,
    drop constraint if exists delivery_operation_events_actor_role_check;

alter table public.delivery_operation_events
    add constraint delivery_operation_events_event_type_check
    check (event_type in (
        'courier_assigned',
        'courier_reassigned',
        'delivery_reported',
        'delivery_confirmed',
        'courier_unable_to_deliver',
        'customer_delivery_problem',
        'customer_support_issue_reported',
        'customer_confirmation_overdue',
        'support_issue_resolved'
    )),
    add constraint delivery_operation_events_actor_role_check
    check (actor_role in ('admin', 'courier', 'customer', 'system'));

create table if not exists public.delivery_support_issues (
    id uuid primary key default gen_random_uuid(),
    reference_code text not null unique
        default ('SUP-' || upper(substr(replace(gen_random_uuid()::text, '-', ''), 1, 8))),
    delivery_request_id uuid not null
        references public.delivery_requests(id) on delete restrict,
    source_event_id uuid not null unique
        references public.delivery_operation_events(id) on delete restrict,
    issue_type text not null check (issue_type in (
        'customer_delivery_problem',
        'customer_support_request',
        'courier_unable_to_deliver',
        'confirmation_overdue'
    )),
    description text not null check (length(trim(description)) between 3 and 1000),
    status text not null default 'open' check (status in ('open', 'resolved')),
    resolution text,
    resolved_by_telegram_id bigint,
    created_at timestamptz not null default now(),
    resolved_at timestamptz,
    constraint delivery_support_issues_resolution_consistency check (
        (status = 'open' and resolution is null and resolved_at is null and resolved_by_telegram_id is null)
        or
        (status = 'resolved' and length(trim(coalesce(resolution, ''))) between 3 and 1000
         and resolved_at is not null
         and resolved_by_telegram_id is not null
         and resolved_by_telegram_id > 0)
    )
);

create index if not exists delivery_support_issues_status_created_idx
    on public.delivery_support_issues(status, created_at desc, id desc);
create index if not exists delivery_support_issues_request_created_idx
    on public.delivery_support_issues(delivery_request_id, created_at desc, id desc);

alter table public.delivery_support_issues enable row level security;
revoke all on table public.delivery_support_issues from public, anon, authenticated;
grant all on table public.delivery_support_issues to service_role;

alter table public.delivery_requests
    add column if not exists last_customer_confirmation_reminder_at timestamptz;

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
        'customer_delivery_problem_admin',
        'customer_support_issue_admin',
        'support_issue_resolved_customer',
        'customer_confirmation_reminder_customer',
        'customer_confirmation_overdue_admin'
    ));

create unique index if not exists payment_notification_outbox_delivery_event_unique
    on public.payment_notification_outbox(delivery_event_id, notification_type, telegram_chat_id)
    where delivery_event_id is not null;

create or replace function public.create_support_issue_from_operation_event()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_issue_type text;
    v_description text;
begin
    v_issue_type := case new.event_type
        when 'customer_delivery_problem' then 'customer_delivery_problem'
        when 'customer_support_issue_reported' then 'customer_support_request'
        when 'courier_unable_to_deliver' then 'courier_unable_to_deliver'
        when 'customer_confirmation_overdue' then 'confirmation_overdue'
        else null
    end;
    if v_issue_type is null then
        return new;
    end if;

    v_description := coalesce(nullif(trim(new.reason), ''),
        case v_issue_type
            when 'confirmation_overdue' then 'Customer confirmation is overdue.'
            else 'No additional details were supplied.'
        end);

    insert into public.delivery_support_issues (
        delivery_request_id, source_event_id, issue_type, description
    ) values (
        new.delivery_request_id, new.id, v_issue_type, left(v_description, 1000)
    )
    on conflict (source_event_id) do nothing;

    return new;
end;
$$;

drop trigger if exists delivery_operation_support_issue_trigger
    on public.delivery_operation_events;
create trigger delivery_operation_support_issue_trigger
after insert on public.delivery_operation_events
for each row execute function public.create_support_issue_from_operation_event();

-- Backfill Phase 2 problem reports created before support tracking existed.
insert into public.delivery_support_issues (
    delivery_request_id, source_event_id, issue_type, description, created_at
)
select
    event.delivery_request_id,
    event.id,
    case event.event_type
        when 'customer_delivery_problem' then 'customer_delivery_problem'
        when 'courier_unable_to_deliver' then 'courier_unable_to_deliver'
    end,
    left(coalesce(nullif(trim(event.reason), ''), 'No additional details were supplied.'), 1000),
    event.created_at
from public.delivery_operation_events as event
where event.event_type in ('customer_delivery_problem', 'courier_unable_to_deliver')
on conflict (source_event_id) do nothing;

create or replace function public.get_customer_support_issue_reference(
    p_request_id uuid,
    p_customer_telegram_id bigint,
    p_idempotency_key text
)
returns jsonb
language sql
stable
security definer
set search_path = pg_catalog, public, pg_temp
as $$
    select jsonb_build_object(
        'id', issue.id,
        'reference_code', issue.reference_code,
        'status', issue.status,
        'created_at', issue.created_at
    )
    from public.delivery_support_issues as issue
    join public.delivery_operation_events as event
      on event.id = issue.source_event_id
    join public.delivery_requests as request
      on request.id = issue.delivery_request_id
    where issue.delivery_request_id = p_request_id
      and request.customer_telegram_id = p_customer_telegram_id
      and event.idempotency_key = p_idempotency_key
    order by issue.created_at desc
    limit 1;
$$;

create or replace function public.create_customer_delivery_support_issue(
    p_request_id uuid,
    p_customer_telegram_id bigint,
    p_description text,
    p_admin_telegram_user_ids bigint[],
    p_idempotency_key text
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $phase3$
declare
    v_request public.delivery_requests%rowtype;
    v_existing public.delivery_operation_events%rowtype;
    v_event public.delivery_operation_events%rowtype;
    v_issue public.delivery_support_issues%rowtype;
    v_admin_id bigint;
begin
    if p_customer_telegram_id is null or p_customer_telegram_id <= 0
       or p_description is null or length(trim(p_description)) not between 3 and 500
       or p_idempotency_key is null
       or length(trim(p_idempotency_key)) not between 1 and 128
       or exists (
           select 1 from unnest(coalesce(p_admin_telegram_user_ids, '{}'::bigint[]))
                as configured_admin(telegram_id)
           where configured_admin.telegram_id <= 0
       ) then
        raise exception 'Invalid customer support issue details';
    end if;

    select * into v_existing
    from public.delivery_operation_events
    where idempotency_key = p_idempotency_key;
    if found then
        if v_existing.delivery_request_id <> p_request_id
           or v_existing.actor_telegram_id <> p_customer_telegram_id
           or v_existing.event_type <> 'customer_support_issue_reported'
           or v_existing.reason <> trim(p_description) then
            raise exception 'Idempotency key was reused for another support report';
        end if;
        select * into v_issue
        from public.delivery_support_issues
        where source_event_id = v_existing.id;
        if not found then
            raise exception 'The saved support report is missing its issue record';
        end if;
        return jsonb_build_object(
            'id', v_issue.id,
            'reference_code', v_issue.reference_code,
            'status', v_issue.status,
            'created_at', v_issue.created_at
        );
    end if;

    select * into v_request
    from public.delivery_requests
    where id = p_request_id
      and customer_telegram_id = p_customer_telegram_id
      and status not in ('completed', 'cancelled')
    for update;
    if not found then
        return null;
    end if;

    insert into public.delivery_operation_events (
        delivery_request_id, event_type, actor_role, actor_telegram_id,
        reason, idempotency_key
    ) values (
        v_request.id, 'customer_support_issue_reported', 'customer',
        p_customer_telegram_id, trim(p_description), p_idempotency_key
    ) returning * into v_event;

    select * into v_issue
    from public.delivery_support_issues
    where source_event_id = v_event.id;
    if not found then
        raise exception 'The support issue trigger did not create an issue record';
    end if;

    for v_admin_id in
        select distinct admin_user.telegram_id
        from unnest(coalesce(p_admin_telegram_user_ids, '{}'::bigint[]))
             as admin_user(telegram_id)
        where admin_user.telegram_id > 0
    loop
        insert into public.payment_notification_outbox (
            payment_event_id, delivery_event_id, notification_type,
            telegram_chat_id, delivery_request_id, notification_payload
        ) values (
            null, v_event.id, 'customer_support_issue_admin',
            v_admin_id, v_request.id,
            jsonb_build_object(
                'issue_reference', v_issue.reference_code,
                'reason', trim(p_description)
            )
        )
        on conflict do nothing;
    end loop;

    return jsonb_build_object(
        'id', v_issue.id,
        'reference_code', v_issue.reference_code,
        'status', v_issue.status,
        'created_at', v_issue.created_at
    );
end;
$phase3$;

create or replace function public.list_admin_delivery_exceptions(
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
    v_issues jsonb;
begin
    select count(*)::integer into v_total
    from public.delivery_support_issues issue
    where issue.status = 'open';

    select coalesce(jsonb_agg(row_data order by created_at desc, id desc), '[]'::jsonb)
    into v_issues
    from (
        select
            issue.id,
            issue.reference_code,
            issue.issue_type,
            issue.description,
            issue.status,
            issue.created_at,
            request.id as delivery_request_id,
            request.reference_code as request_reference_code,
            request.customer_telegram_id,
            request.customer_telegram_username,
            request.pickup_location_name,
            request.dropoff_location_name,
            request.status as delivery_status,
            request.assigned_courier_telegram_id,
            request.assigned_at,
            coalesce(latest_payment.status, 'pending') as payment_status,
            jsonb_build_object(
                'id', issue.id,
                'reference_code', issue.reference_code,
                'issue_type', issue.issue_type,
                'description', issue.description,
                'status', issue.status,
                'created_at', issue.created_at,
                'delivery_request_id', request.id,
                'request_reference_code', request.reference_code,
                'customer_telegram_id', request.customer_telegram_id,
                'customer_telegram_username', request.customer_telegram_username,
                'pickup_location_name', request.pickup_location_name,
                'dropoff_location_name', request.dropoff_location_name,
                'delivery_status', request.status,
                'assigned_courier_telegram_id', request.assigned_courier_telegram_id,
                'assigned_at', request.assigned_at,
                'payment_status', coalesce(latest_payment.status, 'pending')
            ) as row_data
        from public.delivery_support_issues issue
        join public.delivery_requests request on request.id = issue.delivery_request_id
        left join lateral (
            select payment.status
            from public.payments payment
            where payment.delivery_request_id = request.id
            order by payment.created_at desc, payment.id desc
            limit 1
        ) latest_payment on true
        where issue.status = 'open'
        order by issue.created_at desc, issue.id desc
        limit greatest(1, least(coalesce(p_limit, 5), 20))
        offset greatest(coalesce(p_offset, 0), 0)
    ) page;

    return jsonb_build_object('total', v_total, 'issues', v_issues);
end;
$phase3$;

create or replace function public.get_admin_delivery_support_issue(p_issue_id uuid)
returns jsonb
language sql
stable
security definer
set search_path = pg_catalog, public, pg_temp
as $$
    select jsonb_build_object(
        'id', issue.id,
        'reference_code', issue.reference_code,
        'issue_type', issue.issue_type,
        'description', issue.description,
        'status', issue.status,
        'resolution', issue.resolution,
        'created_at', issue.created_at,
        'resolved_at', issue.resolved_at,
        'delivery_request_id', request.id,
        'request_reference_code', request.reference_code,
        'customer_telegram_id', request.customer_telegram_id,
        'customer_telegram_username', request.customer_telegram_username,
        'pickup_location_name', request.pickup_location_name,
        'dropoff_location_name', request.dropoff_location_name,
        'delivery_status', request.status,
        'assigned_courier_telegram_id', request.assigned_courier_telegram_id,
        'assigned_at', request.assigned_at
    )
    from public.delivery_support_issues issue
    join public.delivery_requests request on request.id = issue.delivery_request_id
    where issue.id = p_issue_id;
$$;

create or replace function public.resolve_delivery_support_issue(
    p_issue_id uuid,
    p_admin_telegram_user_id bigint,
    p_resolution text,
    p_idempotency_key text
)
returns boolean
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_issue public.delivery_support_issues%rowtype;
    v_existing public.delivery_operation_events%rowtype;
    v_event public.delivery_operation_events%rowtype;
    v_customer_id bigint;
begin
    if p_admin_telegram_user_id is null or p_admin_telegram_user_id <= 0
       or p_resolution is null or length(trim(p_resolution)) not between 3 and 1000
       or p_idempotency_key is null
       or length(trim(p_idempotency_key)) not between 1 and 128 then
        raise exception 'Invalid support issue resolution details';
    end if;

    select * into v_issue
    from public.delivery_support_issues
    where id = p_issue_id
    for update;
    if not found then
        return false;
    end if;

    select * into v_existing
    from public.delivery_operation_events
    where idempotency_key = p_idempotency_key;
    if found then
        if v_existing.delivery_request_id <> v_issue.delivery_request_id
           or v_existing.actor_telegram_id <> p_admin_telegram_user_id
           or v_existing.event_type <> 'support_issue_resolved'
           or v_existing.reason <> trim(p_resolution) then
            raise exception 'Idempotency key was reused for another support operation';
        end if;
        return v_issue.status = 'resolved';
    end if;

    if v_issue.status <> 'open' then
        return false;
    end if;

    select customer_telegram_id into v_customer_id
    from public.delivery_requests
    where id = v_issue.delivery_request_id;

    insert into public.delivery_operation_events (
        delivery_request_id, event_type, actor_role, actor_telegram_id,
        reason, idempotency_key
    ) values (
        v_issue.delivery_request_id, 'support_issue_resolved', 'admin',
        p_admin_telegram_user_id, trim(p_resolution), p_idempotency_key
    ) returning * into v_event;

    update public.delivery_support_issues
    set status = 'resolved',
        resolution = trim(p_resolution),
        resolved_by_telegram_id = p_admin_telegram_user_id,
        resolved_at = now()
    where id = p_issue_id and status = 'open';

    if not found then
        raise exception 'Support issue was resolved concurrently';
    end if;

    insert into public.payment_notification_outbox (
        payment_event_id, delivery_event_id, notification_type,
        telegram_chat_id, delivery_request_id, notification_payload
    ) values (
        null, v_event.id, 'support_issue_resolved_customer',
        v_customer_id, v_issue.delivery_request_id,
        jsonb_build_object(
            'issue_reference', v_issue.reference_code,
            'resolution', trim(p_resolution)
        )
    )
    on conflict do nothing;

    return true;
end;
$$;

create or replace function public.enqueue_customer_confirmation_reminders(
    p_reminder_hours integer default 24,
    p_admin_telegram_user_ids bigint[] default '{}'::bigint[]
)
returns integer
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_request public.delivery_requests%rowtype;
    v_event public.delivery_operation_events%rowtype;
    v_issue public.delivery_support_issues%rowtype;
    v_admin_id bigint;
    v_count integer := 0;
    v_bucket bigint;
begin
    if p_reminder_hours is null or p_reminder_hours < 1 or p_reminder_hours > 168 then
        raise exception 'Reminder interval must be between 1 and 168 hours';
    end if;

    v_bucket := floor(extract(epoch from now()) / (p_reminder_hours * 3600))::bigint;

    for v_request in
        select request.*
        from public.delivery_requests request
        where request.status = 'awaiting_customer_confirmation'
          and request.delivery_reported_at <= now() - make_interval(hours => p_reminder_hours)
          and (
              request.last_customer_confirmation_reminder_at is null
              or request.last_customer_confirmation_reminder_at
                    <= now() - make_interval(hours => p_reminder_hours)
          )
          and not exists (
              select 1
              from public.delivery_support_issues issue
              where issue.delivery_request_id = request.id
                and issue.status = 'open'
          )
        order by request.delivery_reported_at, request.id
        limit 100
        for update skip locked
    loop
        update public.delivery_requests
        set last_customer_confirmation_reminder_at = now()
        where id = v_request.id;

        insert into public.delivery_operation_events (
            delivery_request_id, event_type, actor_role, actor_telegram_id,
            reason, idempotency_key
        ) values (
            v_request.id, 'customer_confirmation_overdue', 'system', 1,
            'Customer confirmation is overdue.',
            'confirmation-overdue:' || v_request.id::text || ':' || v_bucket::text
        )
        on conflict (idempotency_key) do nothing
        returning * into v_event;

        if v_event.id is null then
            continue;
        end if;

        select * into v_issue
        from public.delivery_support_issues
        where source_event_id = v_event.id;

        insert into public.payment_notification_outbox (
            payment_event_id, delivery_event_id, notification_type,
            telegram_chat_id, delivery_request_id, notification_payload
        ) values (
            null, v_event.id, 'customer_confirmation_reminder_customer',
            v_request.customer_telegram_id, v_request.id,
            jsonb_build_object(
                'issue_reference', v_issue.reference_code,
                'request_reference', v_request.reference_code
            )
        )
        on conflict do nothing;

        for v_admin_id in
            select distinct administrator.telegram_id
            from unnest(coalesce(p_admin_telegram_user_ids, '{}'::bigint[]))
                 as administrator(telegram_id)
            where administrator.telegram_id > 0
        loop
            insert into public.payment_notification_outbox (
                payment_event_id, delivery_event_id, notification_type,
                telegram_chat_id, delivery_request_id, notification_payload
            ) values (
                null, v_event.id, 'customer_confirmation_overdue_admin',
                v_admin_id, v_request.id,
                jsonb_build_object(
                    'issue_reference', v_issue.reference_code,
                    'request_reference', v_request.reference_code
                )
            )
            on conflict do nothing;
        end loop;

        v_count := v_count + 1;
    end loop;

    return v_count;
end;
$$;

create or replace function public.get_admin_operations_dashboard(
    p_status text default 'paid',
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
    v_counts jsonb;
    v_requests jsonb;
    v_activity jsonb;
    v_total integer;
begin
    if p_status not in ('paid', 'accepted', 'in_progress',
                        'awaiting_customer_confirmation', 'completed') then
        raise exception 'Invalid dashboard status';
    end if;

    select jsonb_build_object(
        'paid', count(*) filter (where status = 'paid'),
        'accepted', count(*) filter (where status = 'accepted'),
        'in_progress', count(*) filter (where status = 'in_progress'),
        'awaiting_customer_confirmation',
            count(*) filter (where status = 'awaiting_customer_confirmation'),
        'completed', count(*) filter (where status = 'completed')
    ) into v_counts
    from public.delivery_requests;

    select count(*)::integer into v_total
    from public.delivery_requests
    where status = p_status;

    select coalesce(jsonb_agg(row_data order by created_at desc, id desc), '[]'::jsonb)
    into v_requests
    from (
        select
            request.created_at,
            request.id,
            jsonb_build_object(
                'id', request.id,
                'reference_code', request.reference_code,
                'customer_telegram_id', request.customer_telegram_id,
                'customer_telegram_username', request.customer_telegram_username,
                'pickup_location_name', request.pickup_location_name,
                'dropoff_location_name', request.dropoff_location_name,
                'amount', request.amount,
                'currency', request.currency,
                'status', request.status,
                'payment_status', coalesce(latest_payment.status, 'pending'),
                'assigned_courier_telegram_id', request.assigned_courier_telegram_id,
                'assigned_at', request.assigned_at,
                'created_at', request.created_at,
                'paid_at', request.paid_at,
                'accepted_at', request.accepted_at,
                'in_progress_at', request.in_progress_at,
                'delivery_reported_at', request.delivery_reported_at,
                'completed_at', request.completed_at
            ) as row_data
        from public.delivery_requests request
        left join lateral (
            select payment.status
            from public.payments payment
            where payment.delivery_request_id = request.id
            order by payment.created_at desc, payment.id desc
            limit 1
        ) latest_payment on true
        where request.status = p_status
        order by request.created_at desc, request.id desc
        limit greatest(1, least(coalesce(p_limit, 5), 20))
        offset greatest(coalesce(p_offset, 0), 0)
    ) page;

    select coalesce(jsonb_agg(activity order by created_at desc, id desc), '[]'::jsonb)
    into v_activity
    from (
        select
            event.id,
            event.created_at,
            jsonb_build_object(
                'event_type', event.event_type,
                'actor_role', event.actor_role,
                'actor_telegram_id', event.actor_telegram_id,
                'reason', event.reason,
                'created_at', event.created_at,
                'request_reference', request.reference_code
            ) as activity
        from public.delivery_operation_events event
        join public.delivery_requests request on request.id = event.delivery_request_id
        order by event.created_at desc, event.id desc
        limit 8
    ) recent;

    return jsonb_build_object(
        'counts', coalesce(v_counts, '{}'::jsonb),
        'total', v_total,
        'requests', v_requests,
        'recent_activity', v_activity
    );
end;
$$;

create or replace function public.mark_pending_payment_attempt_terminal(
    p_provider_reference text,
    p_target_status text
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $pay_terminal$
declare
    v_payment public.payments%rowtype;
begin
    if p_provider_reference is null
       or length(trim(p_provider_reference)) = 0
       or p_target_status is null
       or p_target_status not in ('failed', 'abandoned') then
        raise exception 'Invalid terminal payment update';
    end if;

    select * into v_payment
    from public.payments
    where provider = 'paystack'
      and provider_reference = p_provider_reference
    for update;

    if not found or v_payment.status <> 'pending' then
        return null;
    end if;

    update public.payments
       set status = p_target_status,
           updated_at = now()
     where id = v_payment.id
       and status = 'pending'
    returning * into v_payment;

    if not found then
        return null;
    end if;

    return to_jsonb(v_payment);
end;
$pay_terminal$;

-- A pending Paystack attempt is a live payable checkout. Never allow concurrent
-- retries to create a second pending reference for the same delivery.
do $$
begin
    if exists (
        select 1
        from public.payments
        where status = 'pending'
        group by delivery_request_id
        having count(*) > 1
    ) then
        raise exception
            'Cannot enable single-pending-payment protection: duplicate pending attempts exist. Reconcile them with Paystack before applying this migration.';
    end if;
end;
$$;

create unique index if not exists payments_one_pending_attempt_per_delivery_idx
    on public.payments(delivery_request_id)
    where status = 'pending';

revoke all on function public.create_support_issue_from_operation_event()
    from public, anon, authenticated;
revoke all on function public.get_customer_support_issue_reference(uuid, bigint, text)
    from public, anon, authenticated;
revoke all on function public.create_customer_delivery_support_issue(uuid, bigint, text, bigint[], text)
    from public, anon, authenticated;
revoke all on function public.list_admin_delivery_exceptions(integer, integer)
    from public, anon, authenticated;
revoke all on function public.get_admin_delivery_support_issue(uuid)
    from public, anon, authenticated;
revoke all on function public.resolve_delivery_support_issue(uuid, bigint, text, text)
    from public, anon, authenticated;
revoke all on function public.enqueue_customer_confirmation_reminders(integer, bigint[])
    from public, anon, authenticated;
revoke all on function public.get_admin_operations_dashboard(text, integer, integer)
    from public, anon, authenticated;
revoke all on function public.mark_pending_payment_attempt_terminal(text, text)
    from public, anon, authenticated;

grant execute on function public.get_customer_support_issue_reference(uuid, bigint, text)
    to service_role;
grant execute on function public.create_customer_delivery_support_issue(uuid, bigint, text, bigint[], text)
    to service_role;
grant execute on function public.list_admin_delivery_exceptions(integer, integer)
    to service_role;
grant execute on function public.get_admin_delivery_support_issue(uuid)
    to service_role;
grant execute on function public.resolve_delivery_support_issue(uuid, bigint, text, text)
    to service_role;
grant execute on function public.enqueue_customer_confirmation_reminders(integer, bigint[])
    to service_role;
grant execute on function public.get_admin_operations_dashboard(text, integer, integer)
    to service_role;
grant execute on function public.mark_pending_payment_attempt_terminal(text, text)
    to service_role;
