-- Resting paper orders snapshot (updated by live worker)
create table if not exists public.paper_open_orders (
  id text primary key,
  user_id uuid not null references public.paper_accounts (user_id) on delete cascade,
  symbol text not null,
  side text not null,
  type text,
  quantity numeric not null,
  remaining numeric not null,
  price numeric,
  client_order_id text,
  updated_at timestamptz not null default now()
);

create index if not exists paper_open_orders_user_idx
  on public.paper_open_orders (user_id, symbol);

alter table public.paper_open_orders enable row level security;

drop policy if exists paper_open_orders_select_own on public.paper_open_orders;
create policy paper_open_orders_select_own on public.paper_open_orders
  for select to authenticated using (auth.uid() = user_id);
