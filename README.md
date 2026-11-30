# OpenBook

A simulated exchange where autonomous trading agents interact through a centralized limit order book. Batch research CLI, live market worker, FastAPI, and a React terminal UI.

## Quick start (live desk)

Three processes share `runs/` on disk. Prefer a **separate** worker so the API never owns the matching engine:

```bash
# 1) Market worker (always_open = continuous calendar; 1 sim minute ≈ 60 wall seconds)
ASE_SESSION=always_open \
  .venv/bin/python -m engine.live_worker --session always_open --step-ms 100

# 2) API (read-only vs the worker; tails the live day log)
ASE_SESSION=always_open ASE_SEPARATE_WORKER=1 ASE_LIVE=0 \
  .venv/bin/uvicorn api.app:app --host 127.0.0.1 --port 8000

# 3) UI
cd frontend && npm install && npm run dev -- --host 127.0.0.1 --port 5173
```

- UI: http://127.0.0.1:5173/ (Terminal, Overview, **Agents** `/agents`, **Portfolio** `/portfolio`)
- API: http://127.0.0.1:8000/ (`/health`, `/live`, `/live/snapshot`, `/live/series?symbol=ABC`, `/live/strategies`, `/live/portfolio`)
- Session: `--session always_open` or `nyse` (also `ASE_SESSION`)

**Agents** (`/agents`) ranks public strategy aggregates from `/live/strategies`. **Portfolio** (`/portfolio`) shows simulated-desk MTM, holdings, sector weights, strategy day P&amp;L, and an equity curve from closed `day_summary` days — not a user wallet. Paper trading / custom bots are Phase 4.

Production-like Docker: see [docs/DEPLOY.md](docs/DEPLOY.md). Copy `.env.example` → `.env` and set `ASE_CORS_ORIGINS`.

## Data on disk

Default root: `runs/` (override with `ASE_RUNS_DIR`).

| Path | What |
|------|------|
| `runs/live/<YYYY-MM-DD>/events.jsonl` | Append-only live event log (books, trades, session, …) |
| `runs/live/<YYYY-MM-DD>/meta.json` | Day metadata (symbols, tick range, session) |
| `runs/live/<YYYY-MM-DD>/ticks.idx` | Byte offsets into the JSONL by sim tick |
| `runs/live/<YYYY-MM-DD>/checkpoints/` | Periodic sim snapshots for worker restart |
| `runs/live/current.json` | Pointer to the active live day |
| `runs/<run_id>/` | Batch `--record` runs (same JSONL schema family) |

There is **no database**. The API rebuilds snapshots/series by reading these files. Live books are emitted about once per wall second (`wall_ts` / `live_seq` on book events) so the desk chart can update intra-minute. The JSONL grows while the worker runs; checkpoints are for process survival, not for the UI.

## Batch research

```bash
python main.py --days 5 --seed 42
python main.py --days 5 --seed 42 --record
python main.py --days 21 --seed 7
pytest
python experiments/stylized_facts.py --seeds 30 --days 21
```

`--seed` makes runs reproducible. `--record` writes under `runs/<run_id>/` for replay.

### Replay API

```bash
curl http://127.0.0.1:8000/runs
curl 'http://127.0.0.1:8000/runs/<run_id>/snapshot?t=100'
curl 'http://127.0.0.1:8000/runs/<run_id>/series?symbol=ABC'
curl 'http://127.0.0.1:8000/runs/<run_id>/strategies'
# WebSocket: ws://127.0.0.1:8000/runs/<run_id>/play
```

CORS allows local Vite origins (`localhost` / `127.0.0.1` on 5173/4173/3000). Payloads keep the observation contract: no live `Company`, no true FV; headlines expose sign/intensity only.

## Time & session

- **1 tick = 1 trading minute.** NYSE day 09:30–16:00 → 390 ticks/day.
- **`always_open`:** continuous calendar; wall clock advances sim minutes (`elapsed // 60`). Between minute boundaries the worker **live-pulses** agent activity ~1 Hz and publishes book snapshots for the desk.
- **`nyse`:** session calendar with open/close **cross auctions** and overnight gaps.
- Per-symbol circuit breakers (~±7% vs a rolling EMA reference, halt + cooldown).

## Market mechanics

- Price-time CLOB, LIMIT + MARKET (buys capped by reserved `ask×1.05`)
- `$0.01` tick grid; bps spreads on market makers (widen under liquidity stress)
- Top-of-book **depth** (5 levels) on `MarketState`
- Fees, collateral reserve/refund, self-trade prevention
- Order/trade timestamps use **simulation ticks**; live book events also carry **wall_ts**

## Information model

Agents see a public view: BBO, depth, tape copy, sentiment snapshot, filtered headlines (firm / sector / liquidity / macro), and a **private FV estimate** = true FV × (1 + fixed bias + mean-reverting noise). They do not get the live `Company` object.

## Return drivers

| Driver | Implementation |
|--------|----------------|
| Order flow | CLOB matching across agent types |
| Fundamentals | Dailyized PE×EPS path per company |
| Macro / rates | Shared `Economy.risk_free_rate` → interest + PE |
| Flow regimes | `Economy.flow_multiplier` scales participation |
| News / social | Sign-balanced firm events (tagged by symbol) |
| Sector shocks | Industry-scoped events applied to matching listings |
| Competition / politics | Profile-driven rivalry and political calendars |
| Liquidity shocks | Temporary dealer stress (wider MM spreads, smaller size) |

## Listings

32 profile-backed symbols under `company/profiles/*.yaml` (tech, finance, energy, biotech, consumer, industrials, utilities, etc.). Loaded at sim start; liquidity / sector / rivalry fields drive flow and events.

## Research checks

Sanity flags in `main.py` (horizon-aware spread gate: 5–120 bps for `days<=5`, else 5–80).

Multi-seed stylized facts (`experiments/stylized_facts.py`):

- Excess kurtosis of daily returns
- Return AC(1) and squared-return AC(1) (vol clustering)
- Strategy average returns with 95% CI across seeds

## Design decisions and limitations

- **Open/close cross** matches locked/crossed books at a volume-max price; otherwise crosses top-of-book at mid. Empty books still get a mid/BBO mark with zero volume.
- **FV is an estimate, not a secret oracle dump**, but estimates stay anchored near true FV, so price still tracks fundamentals closely.
- **Long-only.** No short selling yet.
- **Breaker** uses a rolling EMA of trade prices plus cooldown after a halt, not a static prior-close band all day.
- **Book** uses `dict` price levels with `min`/`max` best-price scans — fine at current scale; heap/sorted levels are a later optimization if profiling requires it.
- Dividends hit company books only; holders are not paid yet.
- **Live storage** is an unbounded day JSONL today; a bounded hot window + optional downsample is the intended next step if disk/API scan cost matters.

## Layout

```
exchange/      OrderBook, ticks, MarketState / PublicHeadline
engine/        Live worker (`python -m engine.live_worker`), LiveRunner, session
company/       Company, Economy, profiles/*.yaml, competition / politics / events
traders/       strategies
simulation/    Simulation, live_pulse, LiveDayRecorder, checkpoints, run_store
api/           FastAPI live + replay (snapshot / series / strategies / WS)
frontend/      Vite + React terminal + Agents + Portfolio desk
runs/          batch + live JSONL (gitignored)
experiments/   multi-seed stylized facts
main.py        Batch research CLI (`--days`, `--seed`, `--record`)
tests/
docs/          DEPLOY.md and related notes
```
