# OpenBook

**A full-stack simulated stock exchange** — autonomous agents trade on a centralized limit order book, a live worker advances the market in wall-clock time, and humans can paper-trade the same book through a Bloomberg-style React desk.

Built to explore market microstructure, multi-agent systems, and production-shaped infra: FastAPI, Postgres/Supabase auth, durable day logs, checkpoints, and a deployable API (Fly Free, NYSE hours).

---

## Why this project

Most “trading” demos stop at a chart or a toy order form. OpenBook runs a **real matching engine** with:

- **~1,000+ strategy agents** across a multi-sector universe (market makers, momentum, mean reversion, breakout, attention, and more)
- **Session-aware time** — NYSE calendar days or continuous `always_open` for demos
- **Live pulse** — books and tape move about once per second between sim minutes
- **Human paper trading** on the same CLOB (Supabase JWT + Postgres wallets / inbound order queue)
- **Observation contract** — public APIs never leak fundamentals, seeds, or privileged agent state

It’s a portfolio piece for systems thinking: simulation fidelity, API design, real-time UX, and ops (Docker, Fly.io, Vercel).

---

## Live demo

| | |
|--|--|
| **Desk (Vercel)** | https://openbook-ten-nu.vercel.app |
| **API (Fly.io)** | https://openbook-ase.fly.dev |
| **Health** | https://openbook-ase.fly.dev/health |

Sign in via **Account** (top right). First login creates a **$100k** paper wallet.

> Production runs **NYSE hours only** (≈9:20–16:10 America/New_York) on Fly’s Free plan so overnight compute stays near zero. Outside the session the API is down and the desk shows offline — that matches a closed market. See [docs/DEPLOY.md](docs/DEPLOY.md) for Free-plan spend guardrails (never exceed $5 or Fly auto-bills Pay As You Go).

---

## What you can do in the UI

| Route | What it is |
|-------|------------|
| `/` | Live terminal — chart, order book, time & sales, headlines, paper ticket |
| `/trade` | Three-column trade desk — symbols, ticket, positions / working orders |
| `/overview` | Composite mid, movers, news (cached desk bundle) |
| `/markets` | Sector browser + company profiles |
| `/agents` | Public strategy fill aggregates |
| `/portfolio` | **My Paper** wallet or simulated **Desk** MTM |
| `/activity` | Public feed + your paper fills when signed in |

---

## How it works

```
┌─────────────┐     inbound_orders      ┌──────────────────┐
│  React desk │ ───────────────────────► │  FastAPI (Fly)   │
│  (Vercel)   │ ◄── REST / WS tail ───── │  + LiveWorker    │
└─────────────┘                          │  (embedded)      │
                                         └────────┬─────────┘
                                                  │ match + pulse
                                                  ▼
                                         ┌──────────────────┐
                                         │  Simulation /    │
                                         │  Exchange CLOB   │
                                         │  + NPC agents    │
                                         └────────┬─────────┘
                                                  │ append
                                                  ▼
                                         runs/live/YYYY-MM-DD/
                                         events.jsonl + checkpoints
                                                  │
                                         Supabase Postgres
                                         (wallets, fills, queue)
```

1. **`LiveRunner`** maps wall clock → sim ticks (1 tick = 1 trading minute), pulses a subset of agents between minutes, and writes an append-only day log.
2. **API** tails that log for WebSocket/REST desk views; paper orders land in Postgres and are drained into the book by the worker.
3. **Checkpoints** pickle sim state so a restart can resume instead of replaying the whole day.
4. **Desk cache** (`api/live_cache.py`) builds snapshot / strategies / series in **one JSONL pass** with a short TTL so Overview doesn’t N× scan the file.

### Time & sessions

- **`nyse` (production on Fly)** — trade 09:30–16:00 ET; Machine scheduled around the bell.
- **`always_open`** — continuous calendar for local demos; ~1 Hz live pulse between minutes.
- Catch-up is **budgeted per poll** so a long pause can’t block the GIL past Fly health timeouts.

---

## Quick start (local)

Three processes sharing `runs/` — prefer a **separate** worker so the API doesn’t own matching:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env   # then fill Supabase / secrets

set -a; . ./.env; set +a

# 1) Market worker
ASE_SESSION=always_open ASE_AUTH_BACKEND=supabase \
  .venv/bin/python -m engine.live_worker --session always_open --step-ms 100

# 2) API (tails the day log; does not embed the worker)
ASE_SESSION=always_open ASE_SEPARATE_WORKER=1 ASE_LIVE=0 ASE_AUTH_BACKEND=supabase \
  .venv/bin/uvicorn api.app:app --host 127.0.0.1 --port 8000

# 3) UI
cd frontend && npm install && npm run dev -- --host 127.0.0.1 --port 5173
```

- UI: http://127.0.0.1:5173/
- API: http://127.0.0.1:8000/

Without Supabase, use file auth: `ASE_AUTH_BACKEND=file` and `ASE_AUTH_SECRET`.

### Batch research CLI

```bash
.venv/bin/python main.py --days 5 --seed 42
.venv/bin/python main.py --days 5 --seed 42 --record
.venv/bin/pytest
```

---

## Paper trading

1. Register / sign in (Supabase email-password, or local file auth).
2. Place limit/market orders from **Trade** or the Terminal ticket (long-only).
3. API enqueues to `inbound_orders`; the **live worker must be running** to match.
4. Working orders show on Trade / Portfolio; **Cancel** restores reserved cash.
5. `/health` → `live_worker.ok` should be `true` when the desk is live.

Migrations: `supabase/migrations/`. Details: [docs/SUPABASE.md](docs/SUPABASE.md).

---

## Production

| Piece | Host |
|-------|------|
| SPA | Vercel (`VITE_API_BASE` → API origin) |
| API + embedded worker | Fly.io Free — **512MB**, **NYSE RTH schedule**, one Machine |
| Auth + paper DB | Supabase |

See [docs/DEPLOY.md](docs/DEPLOY.md) for Free-plan guardrails, session cron, and the budget kill switch. Prefer Supabase **Session pooler** for `DATABASE_URL` (IPv4). Set a non-default `ASE_AUTH_SECRET` in production.

`/health` returns **503** if the embedded worker thread has died; **200** while booting; body `ok` is true only when the market is ready.

---

## Repository layout

```
exchange/      Limit order book, market state, trades
engine/        LiveWorker + LiveRunner (session clock, pulse, checkpoints)
company/       Profiles, economy, politics, competition shocks
traders/       NPC strategies + PaperTrader
simulation/    Simulation core, paper bridge, live recorder, day store
api/           FastAPI — live desk, auth, paper store, desk cache
frontend/      React desk (Terminal, Trade, Overview, …)
supabase/      SQL migrations for paper trading
docs/          DEPLOY.md, SUPABASE.md
main.py        Batch CLI
tests/         pytest suite
```

### Data on disk (`ASE_RUNS_DIR`, default `runs/`)

| Path | Role |
|------|------|
| `runs/live/<date>/events.jsonl` | Live tape (books, trades, headlines, …) |
| `runs/live/<date>/meta.json` / `ticks.idx` | Day metadata + byte index |
| `runs/live/<date>/checkpoints/` | Restart snapshots |
| `runs/accounts/` | File-mode users / inbound queue |
| `runs/<run_id>/` | Batch `--record` runs |

With Supabase, wallets and the order queue live in Postgres; the tape still lands under `runs/live/`.

---

## Stack

**Python** — FastAPI, uvicorn, psycopg, PyJWT · **Sim** — custom CLOB + multi-agent event queue · **Frontend** — React, Vite, Supabase JS · **Ops** — Docker, Fly.io, Vercel, GitHub Actions

---

## License / disclaimer

Research and demo software. **Not a real exchange.** No real money, no investment advice.
