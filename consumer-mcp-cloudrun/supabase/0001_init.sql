-- Moatpicker: schema for the consumer database.
-- Mirrors the two tables config_store.py reads and writes in the Lazy Theta
-- project (read 2026-12-17), so config_store works unchanged. Every row
-- belongs to one user; RLS lets a signed-in user touch only their own rows.
-- The MCP uses the service key (bypasses RLS) and scopes by user_id itself.

create table public.watchlist_configs (
    user_id     uuid        not null references auth.users(id) on delete cascade,
    ticker      text        not null,
    company     text        not null default '',
    stock_price double precision not null default 0,
    updated_at  timestamptz not null default now(),
    config      jsonb       not null,
    primary key (user_id, ticker)
);

create table public.user_prefs (
    user_id    uuid        primary key references auth.users(id) on delete cascade,
    prefs      jsonb       not null default '{}'::jsonb,
    updated_at timestamptz default now()
);

alter table public.watchlist_configs enable row level security;
alter table public.user_prefs        enable row level security;

create policy "Users manage own configs" on public.watchlist_configs
    for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

create policy "Users manage own prefs" on public.user_prefs
    for all using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- Display reads without the heavy ai_notes key
-- (config_store.load_all_configs(include_ai_notes=False)).
-- security_invoker: the caller's RLS applies through the view.
create view public.watchlist_configs_no_notes
with (security_invoker = on) as
select ticker, company, stock_price, updated_at, user_id,
       config - 'ai_notes' as config
from public.watchlist_configs;
