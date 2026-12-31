-- Paid-request administration: recipient-aware notifications and paid-only review RPCs.
-- The bot server calls these functions with its service-role key; no client policies are added.

alter table public.delivery_requests
    add column if not exists accepted_by_telegram_id bigint,
    add column if not exists accepted_at timestamptz;

alter table public.delivery_requests
    drop constraint if exists delivery_requests_accepted_by_telegram_id_check;

alter table public.delivery_requests
    add constraint delivery_requests_accepted_by_telegram_id_check
    check (accepted_by_telegram_id is null or accepted_by_telegram_id > 0);

alter table public.payment_notification_outbox
    drop constraint if exists payment_notification_outbox_notification_type_check,
    drop constraint if exists payment_notification_outbox_event_type_unique;

alter table public.payment_notification_outbox
    add constraint payment_notification_outbox_notification_type_check
    check (notification_type in ('payment_success', 'admin_paid_request')),
    add constraint payment_notification_outbox_recipient_unique
    unique (payment_event_id, notification_type, telegram_chat_id);

create index if not exists delivery_requests_paid_review_created_idx
    on public.delivery_requests (created_at, id)
    where status = 'paid';

drop function if exists public.complete_paystack_webhook_event(
    uuid, text, boolean, text, text, jsonb
);

create or replace function public.complete_paystack_webhook_event(
    p_event_id uuid,
    p_payment_reference text,
    p_successful boolean,
    p_provider_transaction_id text default null,
    p_payment_method text default null,
    p_provider_metadata jsonb default '{}'::jsonb,
    p_admin_telegram_user_ids bigint[] default '{}'::bigint[]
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
    v_customer_notification_id uuid;
    v_admin_notification_count integer := 0;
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
            on conflict (
                payment_event_id, notification_type, telegram_chat_id
            ) do nothing
            returning id into v_customer_notification_id;

            insert into public.payment_notification_outbox (
                payment_event_id,
                notification_type,
                telegram_chat_id,
                delivery_request_id
            )
            select
                p_event_id,
                'admin_paid_request',
                configured_admin.telegram_user_id,
                v_payment.delivery_request_id
            from (
                select distinct configured.telegram_user_id
                from unnest(coalesce(p_admin_telegram_user_ids, '{}'::bigint[]))
                    as configured(telegram_user_id)
                where configured.telegram_user_id is not null
                  and configured.telegram_user_id > 0
            ) as configured_admin
            on conflict (
                payment_event_id, notification_type, telegram_chat_id
            ) do nothing;

            get diagnostics v_admin_notification_count = row_count;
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
        'customer_notification_id', v_customer_notification_id,
        'admin_notifications_created', v_admin_notification_count
    );
end;
$$;

create or replace function public.list_paid_delivery_requests(
    p_limit integer default 5,
    p_offset integer default 0
)
returns jsonb
language sql
stable
security definer
set search_path = pg_catalog, public, pg_temp
as $$
    with eligible as materialized (
        select
            request.id,
            request.reference_code,
            request.customer_telegram_id,
            request.customer_telegram_username,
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
            successful_payment.status as payment_status
        from public.delivery_requests as request
        join lateral (
            select payment.status
            from public.payments as payment
            where payment.delivery_request_id = request.id
              and payment.status = 'success'
            order by payment.paid_at desc nulls last, payment.created_at desc
            limit 1
        ) as successful_payment on true
        where request.status = 'paid'
    ),
    page_rows as (
        select *
        from eligible
        order by created_at asc, id asc
        limit greatest(1, least(coalesce(p_limit, 5), 20))
        offset greatest(coalesce(p_offset, 0), 0)
    )
    select jsonb_build_object(
        'total', (select count(*) from eligible),
        'requests', coalesce(
            (
                select jsonb_agg(to_jsonb(page_row) order by page_row.created_at, page_row.id)
                from page_rows as page_row
            ),
            '[]'::jsonb
        )
    );
$$;

create or replace function public.get_paid_delivery_request(p_request_id uuid)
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
            request.customer_telegram_id,
            request.customer_telegram_username,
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
            successful_payment.status as payment_status
        from public.delivery_requests as request
        join lateral (
            select payment.status
            from public.payments as payment
            where payment.delivery_request_id = request.id
              and payment.status = 'success'
            order by payment.paid_at desc nulls last, payment.created_at desc
            limit 1
        ) as successful_payment on true
        where request.id = p_request_id
          and request.status = 'paid'
        limit 1
    ) as request_details;
$$;

create or replace function public.accept_paid_delivery_request(
    p_request_id uuid,
    p_admin_telegram_user_id bigint
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_request public.delivery_requests%rowtype;
    v_result jsonb;
begin
    if p_admin_telegram_user_id is null or p_admin_telegram_user_id <= 0 then
        raise exception 'A valid administrator Telegram ID is required';
    end if;

    -- A single conditional UPDATE is the concurrency boundary. PostgreSQL locks
    -- the target row; competing updates wait, then re-evaluate status = 'paid'
    -- against the committed row. Only one different administrator can win.
    update public.delivery_requests as request
       set status = 'accepted',
           accepted_by_telegram_id = p_admin_telegram_user_id,
           accepted_at = now(),
           updated_at = now()
     where request.id = p_request_id
       and request.status = 'paid'
       and exists (
           select 1
           from public.payments as payment
           where payment.delivery_request_id = request.id
             and payment.status = 'success'
       )
    returning request.* into v_request;

    if not found then
        -- If this exact administrator already won, return the committed result.
        -- This makes retries after a lost HTTP response idempotent without allowing
        -- another administrator to overwrite the original acceptance.
        select request.*
          into v_request
          from public.delivery_requests as request
         where request.id = p_request_id
           and request.status = 'accepted'
           and request.accepted_by_telegram_id = p_admin_telegram_user_id;

        if not found then
            return null;
        end if;
    end if;

    select jsonb_build_object(
        'id', v_request.id,
        'reference_code', v_request.reference_code,
        'customer_telegram_id', v_request.customer_telegram_id,
        'customer_telegram_username', v_request.customer_telegram_username,
        'pickup_location_id', v_request.pickup_location_id,
        'pickup_location_name', v_request.pickup_location_name,
        'pickup_location_category', v_request.pickup_location_category,
        'dropoff_location_id', v_request.dropoff_location_id,
        'dropoff_location_name', v_request.dropoff_location_name,
        'dropoff_location_category', v_request.dropoff_location_category,
        'amount', v_request.amount,
        'currency', v_request.currency,
        'status', v_request.status,
        'payment_status', 'success',
        'created_at', v_request.created_at
    ) into v_result;

    return v_result;
end;
$$;

revoke all on function public.complete_paystack_webhook_event(
    uuid, text, boolean, text, text, jsonb, bigint[]
) from public, anon, authenticated;
revoke all on function public.list_paid_delivery_requests(integer, integer)
    from public, anon, authenticated;
revoke all on function public.get_paid_delivery_request(uuid)
    from public, anon, authenticated;
revoke all on function public.accept_paid_delivery_request(uuid, bigint)
    from public, anon, authenticated;

grant execute on function public.complete_paystack_webhook_event(
    uuid, text, boolean, text, text, jsonb, bigint[]
) to service_role;
grant execute on function public.list_paid_delivery_requests(integer, integer)
    to service_role;
grant execute on function public.get_paid_delivery_request(uuid)
    to service_role;
grant execute on function public.accept_paid_delivery_request(uuid, bigint)
    to service_role;
