-- Phase 1: customer delivery tracking, lifecycle milestones, and assignment data foundation.
-- Courier configuration, assignment actions, and courier-facing workflows remain Phase 2.

alter table public.delivery_requests
    drop constraint if exists delivery_requests_status_check;

alter table public.delivery_requests
    add constraint delivery_requests_status_check
    check (status in (
        'pending_payment',
        'paid',
        'accepted',
        'in_progress',
        'awaiting_customer_confirmation',
        'completed',
        'cancelled'
    ));

alter table public.delivery_requests
    add column if not exists paid_at timestamptz,
    add column if not exists in_progress_at timestamptz,
    add column if not exists assigned_courier_telegram_id bigint,
    add column if not exists assigned_at timestamptz,
    add column if not exists delivery_reported_at timestamptz,
    add column if not exists completed_at timestamptz,
    add column if not exists cancelled_at timestamptz;

alter table public.delivery_requests
    add constraint delivery_requests_assignment_fields_check
    check (
        (assigned_courier_telegram_id is null and assigned_at is null)
        or
        (
            assigned_courier_telegram_id is not null
            and assigned_courier_telegram_id > 0
            and assigned_at is not null
        )
    );

update public.delivery_requests
   set paid_at = coalesce(paid_at, updated_at)
 where status in (
     'paid',
     'accepted',
     'in_progress',
     'awaiting_customer_confirmation',
     'completed'
 );

update public.delivery_requests
   set accepted_at = coalesce(accepted_at, updated_at)
 where status in (
     'accepted',
     'in_progress',
     'awaiting_customer_confirmation',
     'completed'
 );

update public.delivery_requests
   set in_progress_at = coalesce(in_progress_at, updated_at)
 where status in (
     'in_progress',
     'awaiting_customer_confirmation',
     'completed'
 );

update public.delivery_requests
   set delivery_reported_at = coalesce(delivery_reported_at, updated_at)
 where status in ('awaiting_customer_confirmation', 'completed');

update public.delivery_requests
   set completed_at = coalesce(completed_at, updated_at)
 where status = 'completed';

update public.delivery_requests
   set cancelled_at = coalesce(cancelled_at, updated_at)
 where status = 'cancelled';

create index if not exists delivery_requests_customer_status_created_idx
    on public.delivery_requests (customer_telegram_id, status, created_at desc, id desc);

create or replace function public.enforce_delivery_request_lifecycle()
returns trigger
language plpgsql
set search_path = pg_catalog, public, pg_temp
as $$
begin
    if new.status is not distinct from old.status then
        return new;
    end if;

    if not (
        (old.status = 'pending_payment' and new.status in ('paid', 'cancelled'))
        or (old.status = 'paid' and new.status = 'accepted')
        or (old.status = 'accepted' and new.status = 'in_progress')
        or (old.status = 'in_progress' and new.status = 'awaiting_customer_confirmation')
        or (
            old.status = 'awaiting_customer_confirmation'
            and new.status = 'completed'
        )
    ) then
        raise exception 'Invalid delivery request status transition: % -> %',
            old.status, new.status;
    end if;

    if new.status = 'in_progress'
       and (
           new.assigned_courier_telegram_id is null
           or new.assigned_at is null
       ) then
        raise exception 'A courier assignment is required before a delivery can start';
    end if;

    if new.status = 'paid' then
        new.paid_at := coalesce(new.paid_at, now());
    elsif new.status = 'accepted' then
        new.accepted_at := coalesce(new.accepted_at, now());
    elsif new.status = 'in_progress' then
        new.in_progress_at := coalesce(new.in_progress_at, now());
    elsif new.status = 'awaiting_customer_confirmation' then
        new.delivery_reported_at := coalesce(new.delivery_reported_at, now());
    elsif new.status = 'completed' then
        new.completed_at := coalesce(new.completed_at, now());
    elsif new.status = 'cancelled' then
        new.cancelled_at := coalesce(new.cancelled_at, now());
    end if;

    new.updated_at := now();
    return new;
end;
$$;

drop trigger if exists delivery_requests_enforce_lifecycle
    on public.delivery_requests;

create trigger delivery_requests_enforce_lifecycle
before update of status on public.delivery_requests
for each row
execute function public.enforce_delivery_request_lifecycle();

revoke all on function public.enforce_delivery_request_lifecycle()
    from public, anon, authenticated;

create or replace function public.transition_delivery_request_status(
    p_request_id uuid,
    p_expected_status text,
    p_target_status text
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_result jsonb;
begin
    if p_expected_status = p_target_status then
        select to_jsonb(request)
          into v_result
          from public.delivery_requests as request
         where request.id = p_request_id
           and request.status = p_target_status;
        return v_result;
    end if;

    if not (
        (p_expected_status = 'pending_payment'
            and p_target_status in ('paid', 'cancelled'))
        or (p_expected_status = 'paid' and p_target_status = 'accepted')
        or (p_expected_status = 'accepted' and p_target_status = 'in_progress')
        or (
            p_expected_status = 'in_progress'
            and p_target_status = 'awaiting_customer_confirmation'
        )
        or (
            p_expected_status = 'awaiting_customer_confirmation'
            and p_target_status = 'completed'
        )
    ) then
        raise exception 'Invalid delivery request status transition: % -> %',
            p_expected_status, p_target_status;
    end if;

    update public.delivery_requests as request
       set status = p_target_status
     where request.id = p_request_id
       and request.status = p_expected_status
    returning to_jsonb(request) into v_result;

    if found then
        return v_result;
    end if;

    -- A repeated request for the same target state is idempotent.
    select to_jsonb(request)
      into v_result
      from public.delivery_requests as request
     where request.id = p_request_id
       and request.status = p_target_status;
    return v_result;
end;
$$;

revoke all on function public.transition_delivery_request_status(uuid, text, text)
    from public, anon, authenticated;
grant execute on function public.transition_delivery_request_status(uuid, text, text)
    to service_role;

create or replace function public.list_customer_delivery_requests(
    p_customer_telegram_id bigint,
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
begin
    if p_customer_telegram_id is null or p_customer_telegram_id <= 0 then
        raise exception 'A valid customer Telegram ID is required';
    end if;
    if p_request_group not in ('active', 'history') then
        raise exception 'A valid customer delivery group is required';
    end if;

    return (
        with eligible as materialized (
            select
                request.id,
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
                request.paid_at,
                request.accepted_at,
                request.in_progress_at,
                request.assigned_at,
                request.delivery_reported_at,
                request.completed_at,
                request.cancelled_at,
                coalesce(latest_payment.status, 'pending') as payment_status
            from public.delivery_requests as request
            left join lateral (
                select payment.status
                from public.payments as payment
                where payment.delivery_request_id = request.id
                order by payment.created_at desc, payment.id desc
                limit 1
            ) as latest_payment on true
            where request.customer_telegram_id = p_customer_telegram_id
              and (
                  (
                      p_request_group = 'active'
                      and request.status in (
                          'pending_payment',
                          'paid',
                          'accepted',
                          'in_progress',
                          'awaiting_customer_confirmation'
                      )
                  )
                  or (
                      p_request_group = 'history'
                      and request.status in ('completed', 'cancelled')
                  )
              )
        ),
        page_rows as (
            select *
            from eligible
            order by
                case
                    when p_request_group = 'history'
                    then coalesce(completed_at, cancelled_at, created_at)
                    else created_at
                end desc,
                id desc
            limit greatest(1, least(coalesce(p_limit, 5), 20))
            offset greatest(coalesce(p_offset, 0), 0)
        )
        select jsonb_build_object(
            'total', (select count(*) from eligible),
            'requests', coalesce(
                (
                    select jsonb_agg(
                        to_jsonb(page_row)
                        order by
                            case
                                when p_request_group = 'history'
                                then coalesce(
                                    page_row.completed_at,
                                    page_row.cancelled_at,
                                    page_row.created_at
                                )
                                else page_row.created_at
                            end desc,
                            page_row.id desc
                    )
                    from page_rows as page_row
                ),
                '[]'::jsonb
            )
        )
    );
end;
$$;

create or replace function public.get_customer_delivery_request(
    p_request_id uuid,
    p_customer_telegram_id bigint
)
returns jsonb
language sql
stable
security definer
set search_path = pg_catalog, public, pg_temp
as $$
    select to_jsonb(request_details)
    from (
        select
            request.id,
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
            request.paid_at,
            request.accepted_at,
            request.in_progress_at,
            request.assigned_at,
            request.delivery_reported_at,
            request.completed_at,
            request.cancelled_at,
            coalesce(latest_payment.status, 'pending') as payment_status
        from public.delivery_requests as request
        left join lateral (
            select payment.status
            from public.payments as payment
            where payment.delivery_request_id = request.id
            order by payment.created_at desc, payment.id desc
            limit 1
        ) as latest_payment on true
        where request.id = p_request_id
          and request.customer_telegram_id = p_customer_telegram_id
        limit 1
    ) as request_details;
$$;

revoke all on function public.list_customer_delivery_requests(bigint, text, integer, integer)
    from public, anon, authenticated;
revoke all on function public.get_customer_delivery_request(uuid, bigint)
    from public, anon, authenticated;

grant execute on function public.list_customer_delivery_requests(bigint, text, integer, integer)
    to service_role;
grant execute on function public.get_customer_delivery_request(uuid, bigint)
    to service_role;
