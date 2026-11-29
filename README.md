# Artificial Stock Exchange with Trading Agents

Python limit-order-book market with heterogeneous agents, multi-name listings, and a NYSE-style trading-minute clock.

## Run

```bash
python main.py --days 5 --seed 42
python main.py --days 5 --seed 42 --record
python main.py --days 21 --seed 7
pytest
python experiments/stylized_facts.py --seeds 30 --days 21

# Live engine worker (writes runs/live/<YYYY-MM-DD>/; unseeded unless --seed for dev)
python -m engine.live_worker --session nyse
# Session switch: --session always_open|nyse

# API tails the live day log (engine never knows about web clients)
# ASE_LIVE=0 replay-only; ASE_SESSION=nyse|always_open; ASE_PRODUCTION=1 disables time_scale≠1
uvicorn api.app:app --host 127.0.0.1 --port 8000
cd frontend && npm install && npm run dev
```

`--seed` makes runs reproducible. `--record` writes a JSONL event log under `runs/<run_id>/` (meta, events, tick index) for replay.

### Replay API (Slice 2)

```bash
uvicorn api.app:app --host 127.0.0.1 --port 8000
curl http://127.0.0.1:8000/runs
curl 'http://127.0.0.1:8000/runs/<run_id>/snapshot?t=100'
curl 'http://127.0.0.1:8000/runs/<run_id>/series?symbol=ABC'
curl 'http://127.0.0.1:8000/runs/<run_id>/strategies'
# WebSocket: ws://127.0.0.1:8000/runs/<run_id>/play
```

CORS allows local Vite origins only (`localhost`/`127.0.0.1` on 5173/4173/3000). Run ids are validated; filesystem paths are not returned. Payloads keep the observation contract: no live `Company`, no true FV, headlines expose sign/intensity only.

### Exchange UI (Slice 3)

Midnight Exchange terminal (`frontend/`): chart + scrubber, depth book, tape, headlines, agent radar. Theme tokens match the project palette (`#0B0F14` / `#22C55E` / `#EF5350` / `#3B82F6`). Vite proxies `/api` and `/ws` to the FastAPI server.

## Time & session

- 1 tick = 1 trading minute; 09:30–16:00 → 390 minutes/day
- Open/close **cross auctions** (locked/crossed → volume-max uniform price; else midpoint match of best bid vs best ask; mid/BBO mark if empty)
- Per-symbol circuit breakers (~±7% vs a **rolling** EMA reference, with halt + cooldown)

## Market mechanics

- Price-time CLOB, LIMIT + MARKET (buys capped by reserved `ask×1.05`)
- `$0.01` tick grid; bps spreads on market makers (widen under liquidity stress)
- Top-of-book **depth** (5 levels) exposed on `MarketState`
- Fees, collateral reserve/refund, self-trade prevention
- Order/trade timestamps use **simulation ticks**, not wall clock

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
| Liquidity shocks | Temporary dealer stress (wider MM spreads, smaller size) |

## Listings

**ABC** Tech, **NBK** Finance, **HLX** Healthcare, **VLT** Utilities, **ORB** Consumer, **FRG** Industrial, **NVA** Biotech.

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

## Layout

```
exchange/      OrderBook, ticks, MarketState / PublicHeadline (matching only)
engine/        Live worker: LiveEngine, SessionController, `python -m engine.worker`
company/       Company, Economy, sector, events
traders/       strategies
simulation/    SimClock, RealClock/ManualClock, SessionPhase, Simulation, recorder
api/           FastAPI replay (list / snapshot / series / strategies / WS play)
frontend/      Vite + React Midnight Exchange UI
runs/          recorded JSONL runs (gitignored)
experiments/   multi-seed stylized facts
main.py        Batch research CLI (`--days`, `--seed`, `--record`)
tests/
```

## Roadmap

**Done:** realism core, multi-name listings, open/close cross, depth, sector/liquidity events, expanded strategies, rolling breakers, observation contract, seed/CLI, stylized-fact harness, run recorder + FastAPI replay (**Slice 2**), exchange UI (**Slice 3**).

**In progress — Live NYSE-hours exchange:** steppable sim, `LiveRunner` + NYSE calendar, per-day `LiveDayRecorder` (`runs/live/<date>/`, `seed: null`), API tails the log (`/live`, `/days`, WS fan-out). Session switch: `ASE_SESSION=nyse|always_open`. Matching stays in `exchange/`.

**Next:** live worker loop (PRE_OPEN → continuous), live WS feed, hosted deploy; after-hours replay of the day.

**Later:** paper trading, shorts, ex-div, earnings calendar, maker–taker, options.
