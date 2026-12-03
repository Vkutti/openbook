# Deploy

| Shape | When |
|-------|------|
| **Fly.io (recommended prod)** | Single Docker Machine: API + **embedded** live worker + volume at `/data` (always-on) |
| **Railway** | Same shape; free plan **sleeps** when idle |
| **Docker Compose** | Sibling `worker` + `api` sharing `ase-data` (local / multi-process) |

Frontend ships on **Vercel** and talks to the public API origin via `VITE_API_BASE`.

Prefer deploys / restarts **outside** 9:30–16:00 America/New_York if you use `ASE_SESSION=nyse`.

## Live URLs

| Piece | URL |
|-------|-----|
| Frontend | https://openbook-ten-nu.vercel.app |
| API (Railway, legacy) | https://openbook-production-17af0e6a.up.railway.app |
| API (Fly) | https://openbook-ase.fly.dev |

---

## Fly.io + Vercel (always-on)

Repo already has root [`fly.toml`](../fly.toml), root [`Dockerfile`](../Dockerfile), and [`.github/workflows/fly-deploy.yml`](../.github/workflows/fly-deploy.yml).

### 0. Prerequisites

- Supabase project with paper migrations applied ([SUPABASE.md](SUPABASE.md)).
- Repo on GitHub: `https://github.com/Vkutti/artificial-stock-exchange`
- Copy [`.env.example`](../.env.example) as a secrets checklist — never commit real secrets.
- Fly account with a **payment method** ([fly.io/trial](https://fly.io/trial)). Trial orgs without a card **stop Machines after ~5 minutes**, which kills the live desk even with `auto_stop_machines = "off"`.

### 1. One-time Fly bootstrap (CLI)

```bash
# https://fly.io/docs/hands-on/install-flyctl/
fly auth login

fly apps create openbook-ase          # skip if name taken; edit fly.toml app =
fly volumes create ase_data --size 3 --region iad

fly secrets set \
  ASE_CORS_ORIGINS=https://openbook-ten-nu.vercel.app \
  ASE_CORS_ORIGIN_REGEX='https://.*\.vercel\.app' \
  DATABASE_URL='postgresql://postgres.PROJECT:PASS@aws-0-REGION.pooler.supabase.com:5432/postgres' \
  SUPABASE_URL=https://YOUR_PROJECT.supabase.co \
  SUPABASE_JWT_SECRET=https://YOUR_PROJECT.supabase.co/auth/v1/.well-known/jwks.json \
  SUPABASE_SECRET_KEY=your-supabase-secret-key

fly deploy
curl -fsS https://openbook-ase.fly.dev/health
```

**Important:**

- Do **not** set `ASE_LIVE=0` or `ASE_SEPARATE_WORKER=1` (embedded worker).
- Do **not** set `ASE_SEED` in production.
- Prefer Supabase **Session pooler** for `DATABASE_URL` (IPv4).
- `fly.toml` sets `auto_stop_machines = "off"` and `min_machines_running = 1` so the desk stays up.
- Machine size defaults to **1GB RAM** (`[[vm]]`); scale up if the worker OOMs.

Non-secret defaults live in `fly.toml` `[env]` (`ASE_PRODUCTION`, `ASE_SESSION=always_open`, etc.).

### 2. Deploy from GitHub

1. Create a deploy token: `fly tokens create deploy -x 999999h`
2. GitHub → repo → **Settings → Secrets and variables → Actions** → New repository secret:
   - Name: `FLY_API_TOKEN`
   - Value: the token
3. Push to `main` (paths under `api/`, `Dockerfile`, `fly.toml`, …) or run the **Fly Deploy** workflow manually (**Actions → Fly Deploy → Run workflow**).

### 3. Point Vercel at Fly

1. Vercel project → Environment Variables:
   ```bash
   VITE_API_BASE=https://openbook-ase.fly.dev
   VITE_SUPABASE_URL=https://YOUR_PROJECT.supabase.co
   VITE_SUPABASE_PUBLISHABLE_KEY=…
   ```
2. Redeploy the frontend (`VITE_*` are **build-time**).
3. Ensure Fly `ASE_CORS_ORIGINS` includes `https://openbook-ten-nu.vercel.app`. For Vercel preview URLs, set `ASE_CORS_ORIGIN_REGEX=https://.*\.vercel\.app`.
4. Supabase Auth redirect allowlist should include the Vercel origin.

See [`frontend/.env.production.example`](../frontend/.env.production.example).

### 4. Smoke

```bash
curl -fsS https://openbook-ase.fly.dev/health
curl -fsS https://openbook-ase.fly.dev/auth/mode
```

Expect `production: true`, then after warmup body `ok: true` with `live_worker.ok: true` / `running: true`, and `mode: supabase`.

`/health` stays **200** while the embedded worker is still booting (so Fly’s grace period can finish). If the worker thread dies, `/health` returns **503** so Fly can recycle the Machine. Prefer Supabase **Session pooler** for `DATABASE_URL`, and set a non-default `ASE_AUTH_SECRET` even in Supabase mode.

- Site title **OpenBook**; Account sign-in works.
- Overview / Terminal show live books and headlines.
- Trade: place a limit → working orders → cancel restores cash.

---

## Railway (optional / legacy)

Same Docker shape: volume at `/data`, embedded worker, `ASE_SESSION=always_open`.

Free plan requires **serverless sleep** — cold `/health` may 502 while waking. Prefer Fly for always-on.

Variables match the Fly secrets list above. Do not set `ASE_LIVE=0` / `ASE_SEPARATE_WORKER=1`.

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

## Frontend (Vercel) — details

1. Prefer **Root Directory** = `frontend`. Root `vercel.json` also builds `frontend/` if Root Directory is `/`.
2. Set `VITE_API_BASE=https://<your-api-host>` (Fly or Railway).
3. Deploy; put that Vercel origin into the API’s `ASE_CORS_ORIGINS`.

Locally leave `VITE_API_BASE` unset — Vite proxies `/api` and `/ws` to `127.0.0.1:8000`.

## Ops notes

- Single uvicorn worker (`--workers 1`) so embedded/tailer state stays coherent.
- Worker restart resumes from the latest checkpoint under the volume.
- `/health` reports `ws_clients`, `ws_limit`, `production`, and current live day.
- Over-cap WebSocket clients get close code **1013**.
- After long freezes/sleep, the live runner re-anchors instead of replaying hours of ticks.
