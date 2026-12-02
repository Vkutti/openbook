# OpenBook

A simulated exchange where autonomous trading agents interact through a centralized limit order book. Batch research CLI, live market worker, FastAPI, and a React desk UI — including Supabase-backed paper trading for humans.

## Quick start (live desk)

Three processes share `runs/` on disk. Prefer a **separate** worker so the API never owns the matching engine:

```bash
# optional: load .env (Supabase auth + DATABASE_URL)
set -a; . ./.env; set +a

# 1) Market worker (always_open = continuous calendar; 1 sim minute ≈ 60 wall seconds)
ASE_SESSION=always_open ASE_AUTH_BACKEND=supabase \
  .venv/bin/python -m engine.live_worker --session always_open --step-ms 100

# 2) API (tails the live day log; does not embed the worker)
ASE_SESSION=always_open ASE_SEPARATE_WORKER=1 ASE_LIVE=0 ASE_AUTH_BACKEND=supabase \
  .venv/bin/uvicorn api.app:app --host 127.0.0.1 --port 8000

# 3) UI
cd frontend && npm install && npm run dev -- --host 127.0.0.1 --port 5173
```

- UI: http://127.0.0.1:5173/
- API: http://127.0.0.1:8000/
- Session: `--session always_open` or `nyse` (also `ASE_SESSION`)

Without Supabase env vars, the API falls back to **file** auth (`ASE_AUTH_BACKEND=file` / `ASE_AUTH_SECRET`).

Production: Vercel (SPA) + Fly.io (Docker API + embedded worker, always-on) — see [docs/DEPLOY.md](docs/DEPLOY.md). Auth + Postgres: [docs/SUPABASE.md](docs/SUPABASE.md).

Current v1 URLs (may change with custom domains):

- Frontend: https://openbook-ten-nu.vercel.app
- API (Fly): https://openbook-ase.fly.dev
- API (Railway, legacy): https://openbook-production-17af0e6a.up.railway.app

### Desk pages

| Route | Role |
|-------|------|
| `/` | Live terminal + paper order ticket |
| `/trade` | Three-column trade desk — symbols, ticket, positions / working orders |
| `/overview` | Composite mid + movers (single cached desk pass) |
| `/markets` | Sector browser + company profiles |
| `/agents` | Public strategy fill aggregates |
| `/portfolio` | **My Paper** wallet or simulated **Desk** MTM (all agents) |
| `/activity` | Public feed + your paper fills when signed in |

Sign in via **Account** (top right). Settings redirects there; first login creates a `$100k` paper account.

### Paper trading

1. Open **Account**, register or sign in (Supabase email/password, or local file auth).
2. Place orders from **Trade** or the Terminal **Paper Ticket** (limit/market, long-only).
3. The API enqueues to Postgres `inbound_orders` (or `runs/accounts/inbound_orders.jsonl` in file mode); the **live worker must be running** to drain the queue into the CLOB.
4. Open / working orders appear on Trade and Portfolio → My Paper; **Cancel** targets a resting order (and supersedes any still-pending submit). Reserved cash is tracked on the wallet.
5. Rejected submits show as `failed` on `GET /me/orders` inbound (Trade queue strip).
6. `GET /me/portfolio`, Portfolio → My Paper, and Activity → My Paper Fills show your book only.

If the API is up but the worker is down, orders queue and never fill — check `/health` → `live_worker.running`.

Key auth / paper env (see [docs/SUPABASE.md](docs/SUPABASE.md) for full detail):

```bash
ASE_AUTH_BACKEND=supabase
DATABASE_URL=postgresql://...
SUPABASE_URL=https://….supabase.co
SUPABASE_JWT_SECRET=…          # or JWKS URL for ES256 projects
SUPABASE_SECRET_KEY=sb_secret_…

# frontend/.env
VITE_SUPABASE_URL=…
VITE_SUPABASE_PUBLISHABLE_KEY=sb_publishable_…
```

Apply SQL under `supabase/migrations/` (paper accounts, inbound queue, open orders, fills, logs).

## Performance notes

Live reads use a **1s TTL single-pass desk cache** (`api/live_cache.py`): one JSONL walk builds snapshot books, strategies, per-symbol series tips, composite mid, and movers. Overview calls `/health` first (fast “connected”), then `/live/snapshot` + `/live/composite` — not 32 parallel `/live/series` scans.

## Data on disk

Default root: `runs/` (override with `ASE_RUNS_DIR`).

| Path | What |
|------|------|
| `runs/live/<YYYY-MM-DD>/events.jsonl` | Append-only live event log (books, trades, portfolio, …) |
| `runs/live/<YYYY-MM-DD>/meta.json` | Day metadata |
| `runs/live/<YYYY-MM-DD>/ticks.idx` | Byte offsets by sim tick |
| `runs/live/<YYYY-MM-DD>/checkpoints/` | Worker restart snapshots |
| `runs/live/current.json` | Active live day pointer |
| `runs/accounts/users.json` | File-auth users (when not on Supabase) |
| `runs/accounts/user_*.json` | Per-user paper wallets / fills (file mode) |
| `runs/accounts/inbound_orders.jsonl` | API → worker order queue (file mode) |
| `runs/<run_id>/` | Batch `--record` runs |

With Supabase, wallets, inbound orders, open orders, and fills live in Postgres; the live tape still lands under `runs/live/`.

## Batch research

```bash
python main.py --days 5 --seed 42
python main.py --days 5 --seed 42 --record
pytest
```

## Time & session

- **1 tick = 1 trading minute.** NYSE day → 390 ticks.
- **`always_open`:** wall clock advances sim minutes; ~1 Hz live pulse between minutes.
- Public payloads never expose `fundamental_value`, `fundamental_price`, raw `magnitude`, or seeds.

## Layout

```
exchange/      OrderBook, MarketState
engine/        live_worker / LiveRunner (drains paper inbound)
company/       profiles, economy, politics, competition
traders/       NPC strategies + PaperTrader
simulation/    Simulation, portfolio_public, paper_bridge, live recorder
api/           FastAPI live + auth + paper store + live_cache
frontend/      Terminal, Trade, Overview, Markets, Agents, Portfolio, Activity
supabase/      paper trading migrations
runs/          live logs (+ file-mode accounts; gitignored)
main.py        Batch CLI
tests/
docs/          DEPLOY.md, SUPABASE.md
```
