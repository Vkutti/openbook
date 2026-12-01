# OpenBook

A simulated exchange where autonomous trading agents interact through a centralized limit order book. Batch research CLI, live market worker, FastAPI, and a React terminal UI — including paper trading for humans.

## Quick start (live desk)

Three processes share `runs/` on disk. Prefer a **separate** worker so the API never owns the matching engine:

```bash
# 1) Market worker (always_open = continuous calendar; 1 sim minute ≈ 60 wall seconds)
ASE_SESSION=always_open \
  .venv/bin/python -m engine.live_worker --session always_open --step-ms 100

# 2) API (tails the live day log; ASE_AUTH_SECRET recommended)
ASE_SESSION=always_open ASE_SEPARATE_WORKER=1 ASE_LIVE=0 \
  ASE_AUTH_SECRET=dev-change-me \
  .venv/bin/uvicorn api.app:app --host 127.0.0.1 --port 8000

# 3) UI
cd frontend && npm install && npm run dev -- --host 127.0.0.1 --port 5173
```

- UI: http://127.0.0.1:5173/
  - Terminal `/` · Overview `/overview` · Agents `/agents` · Portfolio `/portfolio`
  - Markets `/markets` · Activity `/activity` · Settings `/settings` (sign in)
- API: http://127.0.0.1:8000/
- Session: `--session always_open` or `nyse` (also `ASE_SESSION`)

### Desk pages

| Route | Role |
|-------|------|
| `/` | Live terminal + **paper order ticket** |
| `/overview` | Composite mid + movers (single cached desk pass — no 32× series fan-out) |
| `/agents` | Public strategy fill aggregates |
| `/portfolio` | Simulated **desk** MTM (all agents) — not your wallet |
| `/markets` | Sector browser + profile writeups |
| `/activity` | Headlines / tape + your paper fills when signed in |
| `/settings` | Sign in / register (creates `$100k` paper account) |

### Paper trading (Phase 4)

1. Open **Settings**, sign in (first login registers).
2. On the Terminal, use the **Paper ticket** (limit/market, long-only).
3. Orders enqueue to `runs/accounts/inbound_orders.jsonl`; the **worker** injects `user:*` traders into the CLOB.
4. `GET /me/portfolio` and Activity → My fills show your account only.

Set `ASE_AUTH_SECRET` in any shared environment. Default secret is for local dev only.

Production-like Docker: see [docs/DEPLOY.md](docs/DEPLOY.md).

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
| `runs/accounts/users.json` | Paper auth users |
| `runs/accounts/user_*.json` | Per-user paper wallets / fills |
| `runs/accounts/inbound_orders.jsonl` | API → worker order queue |
| `runs/<run_id>/` | Batch `--record` runs |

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
api/           FastAPI live + auth + paper orders + live_cache
frontend/      Terminal, Overview, Agents, Portfolio, Markets, Activity, Settings
runs/          live logs + accounts (gitignored)
main.py        Batch CLI
tests/
```
