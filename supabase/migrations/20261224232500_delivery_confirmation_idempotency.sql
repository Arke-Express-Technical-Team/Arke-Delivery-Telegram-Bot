-- Make one Telegram confirmation message map to exactly one persisted request.
-- The unique index is the concurrency boundary shared by every application instance.

alter table public.delivery_requests
    add column if not exists confirmation_idempotency_key text;

create unique index if not exists delivery_requests_confirmation_idempotency_key_idx
    on public.delivery_requests (confirmation_idempotency_key);
