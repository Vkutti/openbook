# Supabase setup (Auth + Postgres)

Project ref: `gjjfhxuqjfqhulwxdkim`

## 1. Cursor MCP

Config is in [`.cursor/mcp.json`](../.cursor/mcp.json) and `~/.cursor/mcp.json`.

In Cursor: enable the Supabase MCP server, then authenticate (`agent mcp login supabase` or the IDE approve card). Confirm with `agent mcp list`.

Optional: `npx skills add supabase/agent-skills`

## 2. Apply migration

Run the SQL in [`supabase/migrations/20251130200000_paper_trading.sql`](../supabase/migrations/20251130200000_paper_trading.sql) via:

- Supabase Dashboard → SQL Editor → paste & run, or
- Supabase MCP `apply_migration` / SQL tools once authenticated

## 3. Env vars

Backend / worker (`.env`):

```bash
ASE_AUTH_BACKEND=supabase
DATABASE_URL=postgresql://...   # Session or pooler URI from Project Settings → Database
SUPABASE_JWT_SECRET=...         # Project Settings → API → JWT Secret (still used to verify user JWTs)
SUPABASE_URL=https://gjjfhxuqjfqhulwxdkim.supabase.co
SUPABASE_SECRET_KEY=sb_secret_...   # new server key (was service_role JWT)
# SUPABASE_SERVICE_ROLE_KEY=...     # legacy alias — keep until nothing references it
```

Frontend (`frontend/.env` or Vercel):

```bash
VITE_SUPABASE_URL=https://gjjfhxuqjfqhulwxdkim.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
# VITE_SUPABASE_ANON_KEY=...   # legacy fallback until early 2027
```

`createClient` accepts the publishable key in place of anon. Auth user JWTs are unchanged — FastAPI still verifies them with `SUPABASE_JWT_SECRET`.

Without `DATABASE_URL` + `SUPABASE_JWT_SECRET`, the API stays on **file** auth (`runs/accounts/*.json`) for local/tests.

## 4. Auth flow

1. User signs up / signs in on **Settings** via Supabase JS (email/password).
2. Client sends `Authorization: Bearer <access_token>` on `/me`, `/orders`, etc.
3. FastAPI verifies JWT (`audience=authenticated`), upserts `paper_accounts` with $100k.
4. Orders insert into `inbound_orders`; worker claims rows and updates wallets/fills.
5. Durable events land in `app_logs`.

Live market tape remains under `runs/live/` on disk.
