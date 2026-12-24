-- Persist the email address supplied for a Paystack checkout attempt.
-- Nullable for compatibility with existing payment attempts created before this migration.
alter table public.payments
    add column if not exists customer_email text;
