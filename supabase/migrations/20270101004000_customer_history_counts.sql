-- Include history totals by status across all pages.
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
            'completed_count', (select count(*) from eligible where status = 'completed'),
            'cancelled_count', (select count(*) from eligible where status = 'cancelled'),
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

