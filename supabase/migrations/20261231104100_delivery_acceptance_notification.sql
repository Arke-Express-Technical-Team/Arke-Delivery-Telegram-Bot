-- Queue a durable customer notification when an administrator accepts a paid request.
-- Reuse the existing leased notification worker while distinguishing non-payment events.

alter table public.payment_notification_outbox
    alter column payment_event_id drop not null,
    drop constraint if exists payment_notification_outbox_notification_type_check;

alter table public.payment_notification_outbox
    add constraint payment_notification_outbox_notification_type_check
    check (notification_type in (
        'payment_success',
        'admin_paid_request',
        'delivery_accepted'
    ));

create unique index if not exists payment_notification_outbox_delivery_accepted_unique
    on public.payment_notification_outbox (
        delivery_request_id,
        notification_type,
        telegram_chat_id
    )
    where notification_type = 'delivery_accepted';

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
    v_newly_accepted boolean := false;
begin
    if p_admin_telegram_user_id is null or p_admin_telegram_user_id <= 0 then
        raise exception 'A valid administrator Telegram ID is required';
    end if;

    -- The conditional UPDATE is the concurrency boundary. PostgreSQL locks the
    -- target row and re-checks status = 'paid' after a competing transaction commits.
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

    v_newly_accepted := found;

    if not v_newly_accepted then
        -- A retry by the winning administrator is idempotent. Other admins
        -- cannot replace the original actor or timestamp.
        select request.*
          into v_request
          from public.delivery_requests as request
         where request.id = p_request_id
           and request.status = 'accepted'
           and request.accepted_by_telegram_id = p_admin_telegram_user_id;

        if not found then
            return null;
        end if;
    else
        -- This insert commits or rolls back with the status transition. A unique
        -- index protects against accidental duplicate acceptance notifications.
        insert into public.payment_notification_outbox (
            payment_event_id,
            notification_type,
            telegram_chat_id,
            delivery_request_id
        )
        values (
            null,
            'delivery_accepted',
            v_request.customer_telegram_id,
            v_request.id
        )
        on conflict do nothing;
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

revoke all on function public.accept_paid_delivery_request(uuid, bigint)
    from public, anon, authenticated;

grant execute on function public.accept_paid_delivery_request(uuid, bigint)
    to service_role;
