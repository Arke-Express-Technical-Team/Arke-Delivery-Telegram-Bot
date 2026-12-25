-- Add a customer-facing delivery request reference without changing the UUID key.
-- A candidate-specific transaction advisory lock makes existence checks safe
-- against concurrent inserts that happen to generate the same four-character code.

alter table public.delivery_requests
    add column if not exists reference_code text;

create or replace function public.generate_delivery_request_reference_code()
returns text
language plpgsql
volatile
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    v_alphabet constant text := 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789';
    v_candidate text;
    v_index integer;
begin
    loop
        v_candidate := 'ARK-';
        for v_index in 1..4 loop
            v_candidate := v_candidate || substr(
                v_alphabet,
                floor(random() * length(v_alphabet))::integer + 1,
                1
            );
        end loop;

        -- Requests with the same candidate serialize until the first insert commits.
        perform pg_advisory_xact_lock(hashtextextended(v_candidate, 0));
        if not exists (
            select 1
            from public.delivery_requests
            where reference_code = v_candidate
        ) then
            return v_candidate;
        end if;
    end loop;
end;
$$;

create or replace function public.assign_delivery_request_reference_code()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
begin
    if new.reference_code is null then
        new.reference_code := public.generate_delivery_request_reference_code();
    end if;
    return new;
end;
$$;

drop trigger if exists delivery_requests_assign_reference_code on public.delivery_requests;
create trigger delivery_requests_assign_reference_code
    before insert on public.delivery_requests
    for each row
    execute function public.assign_delivery_request_reference_code();

-- Backfill one row per statement so each later generator call sees earlier values
-- written by this transaction, including when a random candidate collides.
do $$
declare
    v_request record;
begin
    for v_request in
        select id
        from public.delivery_requests
        where reference_code is null
        order by created_at, id
    loop
        update public.delivery_requests
           set reference_code = public.generate_delivery_request_reference_code()
         where id = v_request.id;
    end loop;
end;
$$;

alter table public.delivery_requests
    alter column reference_code set not null;

alter table public.delivery_requests
    add constraint delivery_requests_reference_code_format_check
    check (reference_code ~ '^ARK-[A-Z0-9]{4}$');

create unique index delivery_requests_reference_code_unique_idx
    on public.delivery_requests (reference_code);

revoke all on function public.generate_delivery_request_reference_code()
    from public, anon, authenticated;
revoke all on function public.assign_delivery_request_reference_code()
    from public, anon, authenticated;
grant execute on function public.generate_delivery_request_reference_code()
    to service_role;
grant execute on function public.assign_delivery_request_reference_code()
    to service_role;
