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

`createClient` accepts the publishable key in place of anon. FastAPI verifies access tokens in this order:

1. **JWKS / ES256** — from `SUPABASE_JWKS_URL`, or if `SUPABASE_JWT_SECRET` is a `https://…/jwks.json` URL, or default `{SUPABASE_URL}/auth/v1/.well-known/jwks.json` (current Supabase signing keys).
2. **HS256 JWT secret** — legacy shared secret (only when `SUPABASE_JWT_SECRET` is not a URL).
3. **Auth API fallback** — `GET {SUPABASE_URL}/auth/v1/user` with publishable/anon/secret `apikey`.

Without `DATABASE_URL` and a way to verify tokens, the API stays on **file** auth (`runs/accounts/*.json`) for local/tests.

**Important:** Do not put the project UUID in `SUPABASE_JWT_SECRET`. For new projects, the JWKS URL is correct; for older HS256 projects, use Project Settings → API → JWT Secret.

## 4. Auth flow

1. User signs up / signs in via **Account** (top right) using Supabase JS (email/password).
2. Client sends `Authorization: Bearer <access_token>` on `/me`, `/orders`, etc.
3. FastAPI verifies JWT (`audience=authenticated`), upserts `paper_accounts` with $100k.
4. Orders insert into `inbound_orders`; the **live worker** claims rows and updates wallets/fills/open orders.
5. Cancel supersedes matching pending/processing submits, then cancels resting CLOB orders for that symbol (preferring a specific exchange order id when provided).
6. Durable events land in `app_logs`.

## 5. Ops notes

- With `ASE_SEPARATE_WORKER=1` / `ASE_LIVE=0`, the API **does not** run the matching engine. Paper orders stay queued until `engine.live_worker` is running with the same `DATABASE_URL`.
- Worker and API both need `DATABASE_URL` (and JWT verify config) for Supabase paper mode.
- Stale `inbound_orders.status = processing` rows older than ~120s are reclaimed to `pending` on claim.
- Rejected submits are marked `failed` with an error (not silent `done`).
- Live market tape remains under `runs/live/` on disk.
