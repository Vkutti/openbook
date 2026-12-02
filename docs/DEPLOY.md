# Deploy

Two shapes:

| Shape | When |
|-------|------|
| **Railway (v1 prod)** | Single Docker service: API + **embedded** live worker + volume at `/data` |
| **Docker Compose** | Sibling `worker` + `api` sharing `ase-data` (local / multi-process reference) |

Frontend ships on **Vercel** and talks to the public API origin via `VITE_API_BASE`.

Prefer deploys / restarts **outside** 9:30–16:00 America/New_York if you use `ASE_SESSION=nyse`.

## First production deploy (Railway + Vercel)

**Live v1 (Dec 2026):**

| Piece | URL |
|-------|-----|
| Frontend | https://openbook-ten-nu.vercel.app |
| API | https://openbook-production-17af0e6a.up.railway.app |

Railway project `openbook` uses a volume at `/data`, embedded worker, `ASE_SESSION=always_open`. Vercel project root is `frontend`.

### 0. Prerequisites

- Supabase project with paper migrations applied ([SUPABASE.md](SUPABASE.md) / `supabase/migrations/`).
- Repo pushed to GitHub (or deploy from local with Railway/Vercel CLIs logged in).
- Copy [`.env.example`](../.env.example) as a checklist — never commit real secrets.

### 1. Railway (backend)

1. Create a Railway project from this repo (Dockerfile at repo root).
2. Attach a **volume** with mount path `/data` (so `ASE_RUNS_DIR=/data/runs` persists).
3. Set variables (at minimum):

   ```bash
   ASE_PRODUCTION=1
   ASE_SESSION=always_open
   ASE_RUNS_DIR=/data/runs
   ASE_LOG_JSON=1
   ASE_MAX_WS=64
   ASE_AUTH_BACKEND=supabase
   ASE_CORS_ORIGINS=https://YOUR_VERCEL_APP.vercel.app
   DATABASE_URL=…
   SUPABASE_URL=…
   SUPABASE_JWT_SECRET=…   # JWKS URL or HS256 secret
   SUPABASE_SECRET_KEY=…
   ```

   Do **not** set `ASE_LIVE=0` or `ASE_SEPARATE_WORKER=1` on this service (embedded worker).
   Do **not** set `ASE_SEED` in production.

   **Postgres from Railway:** the direct `db.*.supabase.co` host is IPv6-only.
   Either set `DATABASE_URL` to the Supabase **Session pooler** (IPv4) from
   Dashboard → Connect, or enable Outbound IPv6 on the Railway service
   (`railway outbound-network ipv6 enable` + GraphQL `ipv6EgressEnabled`).

   **Free plan sleep:** Railway may freeze the container when idle. The live
   runner re-anchors after long wall-clock gaps instead of replaying hours of
   ticks. Expect a cold `/health` 502 while the service wakes; keep traffic on
   the desk or upgrade if you need always-on.

4. Deploy; note the public HTTPS origin (e.g. `https://….up.railway.app`).
5. Smoke:

   ```bash
   curl -fsS https://YOUR_RAILWAY_HOST/health
   curl -fsS https://YOUR_RAILWAY_HOST/auth/mode
   ```

   Expect `production: true`, `live_worker.running: true` (after warmup), and `mode: supabase` with `database: true`.

CLI sketch (after `railway login`):

```bash
railway init   # or link existing project
railway volume add --mount-path /data   # if not added in dashboard
railway variables set ASE_PRODUCTION=1 ASE_SESSION=always_open …
railway up
```

### 2. Vercel (frontend)

1. New Vercel project; **Root Directory** = `frontend` (preferred).
   If Root Directory is left as `/`, the repo-root `vercel.json` installs/builds
   `frontend/` for you — either setup works.
2. Build / env variables:

   ```bash
   VITE_API_BASE=https://YOUR_RAILWAY_HOST
   VITE_SUPABASE_URL=https://YOUR_PROJECT.supabase.co
   VITE_SUPABASE_PUBLISHABLE_KEY=…
   ```

   `VITE_*` are **build-time** — redeploy the frontend if the API URL changes.
3. Deploy; note the production origin.
4. Put that origin into Railway `ASE_CORS_ORIGINS` (comma-separated if you also allow preview URLs). Redeploy the API if CORS was empty on first boot.
5. Confirm Supabase Auth redirect URLs allow your Vercel origin (and `/?account=1` if using password reset).

See [`frontend/.env.production.example`](../frontend/.env.production.example).

### 3. End-to-end smoke

- Site title **OpenBook**; Account sign-in works.
- Terminal / Overview show live books.
- Trade: place a limit → working orders → cancel restores cash.
- With Terminal open, `/health` `ws_clients` should be &gt; 0.

---

## Backend (Docker Compose — split worker)

```bash
cp .env.example .env
# Set ASE_CORS_ORIGINS to your Vercel URL(s), comma-separated
# Compose uses ASE_LIVE=0 + ASE_SEPARATE_WORKER=1 on the api service
docker compose up -d --build
curl -fsS http://127.0.0.1:8000/health
```

Key env:

- `ASE_PRODUCTION=1` — fail-closed CORS if origins unset; time_scale locked to 1
- `ASE_CORS_ORIGINS` — required in production (no `*`)
- `ASE_SESSION=nyse|always_open`
- `ASE_MAX_WS` — concurrent WebSocket cap (default 64)
- `ASE_LOG_JSON=1` — structured stdout for containers
- Do **not** set `ASE_SEED` in production
- **Supabase:** `DATABASE_URL`, `SUPABASE_JWT_SECRET`, `ASE_AUTH_BACKEND=supabase` on API + worker; frontend `VITE_SUPABASE_URL` + `VITE_SUPABASE_PUBLISHABLE_KEY` (see [SUPABASE.md](SUPABASE.md))

Fly.io template: `deploy/fly.toml.example` (attach a volume at `/data`).

## Frontend (Vercel) — details

From `frontend/`:

1. Set env `VITE_API_BASE=https://<your-api-host>` (build-time).
2. Deploy (`vercel` or Git integration). `vercel.json` SPA-rewrites `/` → `index.html`.
3. Put that Vercel origin into the API’s `ASE_CORS_ORIGINS`.

Locally leave `VITE_API_BASE` unset — Vite proxies `/api` and `/ws` to `127.0.0.1:8000`.

## Ops notes

- Single uvicorn worker (`--workers 1`) so embedded/tailer state stays coherent.
- Worker restart resumes from the latest checkpoint under the volume.
- `/health` reports `ws_clients`, `ws_limit`, `production`, and current live day.
- Over-cap WebSocket clients get close code **1013**.
