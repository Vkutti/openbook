# Deploy — Phase 8

Two processes share one volume: **worker** (matching + day logs) and **API** (HTTP/WS, tails logs). Frontend on Vercel talks to the public API origin.

## Layout

| Piece | Role |
|-------|------|
| `worker` | `python -m engine.live_worker --production` — writes `runs/live/<date>/` |
| `api` | `uvicorn api.app:app` with `ASE_LIVE=0` + `ASE_SEPARATE_WORKER=1` — reads same volume |
| Volume | `/data/runs` (`ASE_RUNS_DIR`) — checkpoints + day archives |
| Frontend | Vite build on Vercel; `VITE_API_BASE` → API origin |

Prefer deploys / restarts **outside** 9:30–16:00 America/New_York.

## Backend (Docker Compose)

```bash
cp .env.example .env
# Set ASE_CORS_ORIGINS to your Vercel URL(s), comma-separated
docker compose up -d --build
curl -fsS http://127.0.0.1:8000/health
```

Key env (see `.env.example`):

- `ASE_PRODUCTION=1` — fail-closed CORS if origins unset; time_scale locked to 1
- `ASE_CORS_ORIGINS` — required in production (no `*`)
- `ASE_SESSION=nyse|always_open`
- `ASE_MAX_WS` — concurrent WebSocket cap (default 64)
- `ASE_LOG_JSON=1` — structured stdout for containers
- Do **not** set `ASE_SEED` in production (live is unseeded)
- **Supabase:** `DATABASE_URL`, `SUPABASE_JWT_SECRET`, `ASE_AUTH_BACKEND=supabase` on API + worker; frontend `VITE_SUPABASE_URL` + `VITE_SUPABASE_PUBLISHABLE_KEY` (`sb_publishable_...`; see [SUPABASE.md](SUPABASE.md))

Fly.io template: `deploy/fly.toml.example` (attach a volume at `/data`).

## Frontend (Vercel)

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
