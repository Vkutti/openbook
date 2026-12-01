-- OpenBook paper trading + logging (Supabase Postgres)
-- Linked to auth.users; API/worker use service role.

create extension if not exists pgcrypto;

create table if not exists public.paper_accounts (
  user_id uuid primary key references auth.users (id) on delete cascade,
  username text unique not null,
  cash numeric not null default 100000,
  reserved_cash numeric not null default 0,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.paper_positions (
  user_id uuid not null references public.paper_accounts (user_id) on delete cascade,
  symbol text not null,
  quantity numeric not null default 0,
  primary key (user_id, symbol)
);

create table if not exists public.paper_fills (
  id bigserial primary key,
  user_id uuid not null references public.paper_accounts (user_id) on delete cascade,
  order_id text,
  tick integer,
  symbol text not null,
  side text not null,
  type text,
  quantity numeric not null,
  price numeric,
  created_at timestamptz not null default now()
);

create index if not exists paper_fills_user_created_idx
  on public.paper_fills (user_id, created_at desc);

create table if not exists public.inbound_orders (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  username text,
  action text not null check (action in ('submit', 'cancel')),
  symbol text,
  side text,
  type text,
  quantity numeric,
  price numeric,
  client_order_id text,
  status text not null default 'pending'
    check (status in ('pending', 'processing', 'done', 'failed')),
  error text,
  enqueued_at timestamptz not null default now(),
  processed_at timestamptz
);

create index if not exists inbound_orders_pending_idx
  on public.inbound_orders (status, enqueued_at)
  where status = 'pending';

create table if not exists public.app_logs (
  id bigserial primary key,
  level text not null default 'info',
  source text not null,
  event text not null,
  user_id uuid,
  payload jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

create index if not exists app_logs_created_idx
  on public.app_logs (created_at desc);

alter table public.paper_accounts enable row level security;
alter table public.paper_positions enable row level security;
alter table public.paper_fills enable row level security;
alter table public.inbound_orders enable row level security;
alter table public.app_logs enable row level security;

-- Authenticated users can read their own paper state (writes go through service role / API)
drop policy if exists paper_accounts_select_own on public.paper_accounts;
create policy paper_accounts_select_own on public.paper_accounts
  for select to authenticated using (auth.uid() = user_id);

drop policy if exists paper_positions_select_own on public.paper_positions;
create policy paper_positions_select_own on public.paper_positions
  for select to authenticated using (auth.uid() = user_id);

drop policy if exists paper_fills_select_own on public.paper_fills;
create policy paper_fills_select_own on public.paper_fills
  for select to authenticated using (auth.uid() = user_id);

drop policy if exists inbound_orders_select_own on public.inbound_orders;
create policy inbound_orders_select_own on public.inbound_orders
  for select to authenticated using (auth.uid() = user_id);
