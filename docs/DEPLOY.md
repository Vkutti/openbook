# Deploy

| Shape | When |
|-------|------|
| **Fly.io (recommended prod)** | Single 512MB Machine: API + embedded worker; **NYSE hours only** (Free plan) |
| **Railway** | Same Docker shape; free plan **sleeps** when idle (tape freezes — demo only) |
| **Docker Compose** | Sibling `worker` + `api` sharing `ase-data` (local / multi-process) |

Frontend ships on **Vercel** and talks to the public API origin via `VITE_API_BASE`.

Prefer deploys / restarts **outside** 9:30–16:00 America/New_York.

## Live URLs

| Piece | URL |
|-------|-----|
| Frontend | https://openbook-ten-nu.vercel.app |
| API (Fly) | https://openbook-ase.fly.dev |
| API (Railway, legacy) | https://openbook-production-17af0e6a.up.railway.app |

---

## Fly.io Free plan (cost guardrails)

OpenBook is sized to stay on Fly’s **personal Free plan** (~**$5/mo** with a card).

**Danger:** if usage exceeds $5, Fly **auto-upgrades to Pay As You Go and bills the whole month** from the first cent. There is no hard spend cap. Spend alerts only email.

### Cost posture

| Item | Setting | Why |
|------|---------|-----|
| VM | `shared-cpu-1x` / **512MB** | 1GB alone (~$6.70/mo) blows past $5 |
| Count | **1 Machine** (`fly deploy --ha=false`) | Free allows few Machines; extras cost |
| Session | `ASE_SESSION=nyse` | Accurate RTH tape; closed after hours |
| Schedule | start ~09:20 / stop ~16:10 ET weekdays | Near-zero overnight/weekend compute |
| Autostart | `auto_start_machines = false` | After-hours page loads must not wake billing |
| Min running | `0` | Scheduled stops must stick |
| WS cap | `ASE_MAX_WS=16` | Headroom on 512MB |
| Volume | `ase_data` 3GB | Still bills while stopped; never extend past 5GB |

Est. RTH-only 512MB + 3GB volume ≈ **~$1.2–1.5/mo** (comfortable under $5).

### Manual dashboard steps (do these once)

1. Confirm org is on **Free** (not Pay As You Go): [Billing](https://fly.io/dashboard/personal/billing)
2. Set a **spend alert at $4**
3. Never click **Upgrade to Pay As You Go**
4. Never raise memory/CPU in the dashboard

### Kill switch

If you need to halt all compute immediately (or billing looks hot):

- GitHub → Settings → Variables → Actions → `ASE_FLY_BUDGET_FORCE_STOP` = `1`
- Or: `bash scripts/fly_budget_guard.sh stop`
- Session schedule will keep Machines stopped while the variable is set

Clear the variable and re-run **Fly Session Schedule** (action `start` or wait for next RTH window) to resume.

### Workflows

| Workflow | Role |
|----------|------|
| [fly-deploy.yml](../.github/workflows/fly-deploy.yml) | Deploy with `--ha=false` + size check |
| [fly-session-schedule.yml](../.github/workflows/fly-session-schedule.yml) | Every 15m weekdays: start/stop for RTH |
| [fly-budget-guard.yml](../.github/workflows/fly-budget-guard.yml) | Every 6h: enforce 1×512MB; honor force-stop |

---

## Fly.io + Vercel

Repo has root [`fly.toml`](../fly.toml), [`Dockerfile`](../Dockerfile), and the workflows above.

### 0. Prerequisites

- Supabase project with paper migrations ([SUPABASE.md](SUPABASE.md)).
- Repo on GitHub with secret `FLY_API_TOKEN`.
- Fly **Free** org with a card (needed for the $5/mo allowance / always-on during RTH).

### 1. One-time Fly bootstrap (CLI)

```bash
fly auth login
fly apps create openbook-ase          # skip if exists; edit fly.toml app =
fly volumes create ase_data --size 3 --region iad

fly secrets set \
  ASE_CORS_ORIGINS=https://openbook-ten-nu.vercel.app \
  ASE_CORS_ORIGIN_REGEX='https://.*\.vercel\.app' \
  ASE_AUTH_SECRET='long-random-string' \
  DATABASE_URL='postgresql://postgres.PROJECT:PASS@aws-0-REGION.pooler.supabase.com:5432/postgres' \
  SUPABASE_URL=https://YOUR_PROJECT.supabase.co \
  SUPABASE_JWT_SECRET=https://YOUR_PROJECT.supabase.co/auth/v1/.well-known/jwks.json \
  SUPABASE_SECRET_KEY=your-supabase-secret-key

fly deploy --ha=false
fly scale memory 512 -a openbook-ase
```

**Important:**

- Do **not** set `ASE_LIVE=0` or `ASE_SEPARATE_WORKER=1`.
- Do **not** set `ASE_SEED` in production.
- Prefer Supabase **Session pooler** for `DATABASE_URL` (IPv4).
- Production session is **`nyse`** (9:30–16:00 ET). Outside RTH the Machine is stopped — FE shows offline until next open.

### 2. Deploy from GitHub

Push to `main` or **Actions → Fly Deploy → Run workflow**. Deploy always uses `--ha=false`.

### 3. Point Vercel at Fly

```bash
VITE_API_BASE=https://openbook-ase.fly.dev
VITE_SUPABASE_URL=https://YOUR_PROJECT.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=…
```

Redeploy the frontend (`VITE_*` are build-time). Keep `ASE_CORS_ORIGINS` / `ASE_CORS_ORIGIN_REGEX` in sync.

### 4. Smoke (during RTH, or after manual start)

```bash
# optional off-hours:
# gh workflow run "Fly Session Schedule" -f action=start

curl -fsS https://openbook-ase.fly.dev/health
curl -fsS https://openbook-ase.fly.dev/auth/mode
curl -fsS https://openbook-ase.fly.dev/session
```

Expect `production: true`, `session_mode: nyse`, and after warmup `ok: true` with `live_worker.ok: true`. `/health` returns **503** if the embedded worker thread has died.

### Fallbacks when Fly is stopped

| Mode | When | Accuracy |
|------|------|----------|
| Fly RTH | Weekday session | Continuous tape during open |
| Local worker + API | Dev / budget stop | Accurate while your laptop runs |
| Railway legacy | Emergency demo | Sleeps when idle — tape freezes |

---

## Railway (optional / legacy)

Same Docker shape: volume at `/data`, embedded worker. Free plan sleeps when idle — **not** accurate overnight. Prefer Fly RTH schedule.

Do not set `ASE_LIVE=0` / `ASE_SEPARATE_WORKER=1`.

---

## Backend (Docker Compose — split worker)

```bash
cp .env.example .env
docker compose up -d --build
curl -fsS http://127.0.0.1:8000/health
```

Key env: `ASE_PRODUCTION`, `ASE_CORS_ORIGINS`, `ASE_SESSION=nyse|always_open`, `ASE_MAX_WS`, Supabase vars (see [SUPABASE.md](SUPABASE.md)).

## Frontend (Vercel)

1. Root Directory = `frontend` (or root `vercel.json`).
2. `VITE_API_BASE=https://openbook-ase.fly.dev`
3. Put the Vercel origin in API CORS.

## Ops notes

- Single uvicorn worker (`--workers 1`).
- Worker restart resumes from checkpoints under the volume.
- Catch-up is budgeted per poll so long pauses don’t stall `/health`.
- Over-cap WebSocket clients get close code **1013**.
