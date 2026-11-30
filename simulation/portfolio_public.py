"""Public simulated-desk portfolio aggregates (no named wallets / FV / seeds)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Optional

from company.profiles_loader import load_all_profiles, public_slice
from simulation.day_store import iter_day_events, list_days
from simulation.lifecycle import mark_price, strategy_name, trader_equity
from simulation.live_recorder import live_root


def _public_mark(simulation, symbol: str) -> float:
    """Mark for display: last trade → prior close → 0 (never expose FV)."""
    px = simulation.exchange.get_last_trade_price(symbol)
    if px is not None:
        return float(px)
    prior = simulation.prior_close.get(symbol)
    if prior is not None:
        return float(prior)
    return 0.0


def desk_aggregate(simulation) -> dict[str, Any]:
    """Intraday / live desk rollup from in-process Simulation."""
    # Internal MTM may use FV fallback via mark_price; public mark field does not.
    prices = {sym: mark_price(simulation, sym) for sym in simulation.companies}
    cash = 0.0
    by_symbol_shares: dict[str, int] = defaultdict(int)
    by_strategy: dict[str, dict] = {}
    tracker = getattr(simulation, "equity_tracker", None)
    open_eq = getattr(tracker, "open_equity", None) or {}

    day_open_mtm = 0.0
    for t in simulation.traders:
        sym = getattr(t, "symbol", None) or simulation.primary_symbol
        cash += float(t.money)
        shares = int(t.shares)
        by_symbol_shares[sym] += shares
        mtm = trader_equity(t, prices)
        o = float(open_eq.get(t.trader_id, mtm))
        day_open_mtm += o
        st = strategy_name(t)
        bucket = by_strategy.setdefault(
            st,
            {
                "type": st,
                "n_agents": 0,
                "mtm": 0.0,
                "day_pnl": 0.0,
                "open_equity": 0.0,
            },
        )
        bucket["n_agents"] += 1
        bucket["mtm"] += mtm
        bucket["open_equity"] += o
        bucket["day_pnl"] += mtm - o

    holdings = []
    securities_value = 0.0
    profiles = {}
    try:
        profiles = load_all_profiles()
    except Exception:
        profiles = {}

    for sym, shares in sorted(by_symbol_shares.items()):
        if shares <= 0 and sym not in simulation.companies:
            continue
        mark = _public_mark(simulation, sym)
        # Value holdings with internal mark for coherent MTM; display mark is public
        internal = float(prices.get(sym) or mark or 0.0)
        mv = shares * internal
        securities_value += mv
        sector = None
        if sym in profiles:
            sector = profiles[sym].get("sector")
        elif sym in simulation.companies:
            sector = getattr(simulation.companies[sym], "industry", None)
        holdings.append(
            {
                "symbol": sym,
                "shares": int(shares),
                "mark": round(mark, 4) if mark else round(internal, 4),
                "market_value": round(mv, 2),
                "sector": sector,
            }
        )

    mtm = cash + securities_value
    day_pnl = mtm - day_open_mtm if day_open_mtm else 0.0
    day_return = (day_pnl / day_open_mtm) if day_open_mtm > 1e-9 else 0.0

    for h in holdings:
        h["weight"] = round(h["market_value"] / mtm, 6) if mtm > 1e-9 else 0.0

    strategy_rows = []
    for st, bucket in sorted(by_strategy.items(), key=lambda kv: -kv[1]["mtm"]):
        o = bucket["open_equity"]
        pnl = bucket["day_pnl"]
        strategy_rows.append(
            {
                "type": st,
                "n_agents": bucket["n_agents"],
                "mtm": round(bucket["mtm"], 2),
                "day_pnl": round(pnl, 2),
                "return_pct": round((pnl / o) * 100.0, 4) if o > 1e-9 else 0.0,
            }
        )

    sector_breakdown = _sector_breakdown(holdings, mtm)

    return {
        "equity": {
            "mtm": round(mtm, 2),
            "cash": round(cash, 2),
            "securities_value": round(securities_value, 2),
            "day_open_mtm": round(day_open_mtm, 2),
            "day_pnl": round(day_pnl, 2),
            "day_return_pct": round(day_return * 100.0, 4),
        },
        "holdings_by_symbol": holdings,
        "by_strategy": strategy_rows,
        "sector_breakdown": sector_breakdown,
        "tick": int(getattr(simulation, "current_tick", 0) or 0),
    }


def _sector_breakdown(holdings: list, mtm: float) -> list[dict]:
    buckets: dict[str, float] = defaultdict(float)
    for h in holdings:
        sec = h.get("sector") or "Unknown"
        buckets[sec] += float(h.get("market_value") or 0.0)
    rows = []
    for sector, value in sorted(buckets.items(), key=lambda kv: -kv[1]):
        rows.append(
            {
                "sector": sector,
                "market_value": round(value, 2),
                "weight": round(value / mtm, 6) if mtm > 1e-9 else 0.0,
            }
        )
    return rows


def desk_from_day_summary(summary: dict) -> dict[str, Any]:
    """Rebuild a desk-ish view from a public day_summary event (EOD)."""
    strategies = summary.get("strategies") or []
    mtm = sum(float(s.get("close_equity") or 0.0) for s in strategies)
    open_mtm = sum(float(s.get("open_equity") or 0.0) for s in strategies)
    day_pnl = sum(float(s.get("pnl") or 0.0) for s in strategies)
    by_strategy = [
        {
            "type": s.get("type"),
            "n_agents": s.get("n_agents"),
            "mtm": round(float(s.get("close_equity") or 0.0), 2),
            "day_pnl": round(float(s.get("pnl") or 0.0), 2),
            "return_pct": float(s.get("return_pct") or 0.0),
        }
        for s in strategies
        if s.get("type")
    ]
    # Symbol closes as mark proxies; no share inventory in day_summary
    holdings = []
    symbols = summary.get("symbols") or {}
    profiles = {}
    try:
        profiles = load_all_profiles()
    except Exception:
        profiles = {}
    for sym, ohlc in sorted(symbols.items()):
        close = ohlc.get("close")
        if close is None:
            continue
        sector = profiles.get(sym, {}).get("sector")
        holdings.append(
            {
                "symbol": sym,
                "shares": None,
                "mark": round(float(close), 4),
                "market_value": None,
                "weight": None,
                "sector": sector,
            }
        )
    return {
        "equity": {
            "mtm": round(mtm, 2),
            "cash": None,
            "securities_value": None,
            "day_open_mtm": round(open_mtm, 2),
            "day_pnl": round(day_pnl, 2),
            "day_return_pct": round((day_pnl / open_mtm) * 100.0, 4) if open_mtm > 1e-9 else 0.0,
        },
        "holdings_by_symbol": holdings,
        "by_strategy": by_strategy,
        "sector_breakdown": [],
        "tick": summary.get("tick"),
        "lifecycle_today": summary.get("lifecycle"),
    }


def equity_curve_from_runs(runs_dir=None) -> list[dict]:
    """Scan live day logs for day_summary → equity curve points."""
    curve = []
    for meta in list_days(runs_dir=runs_dir):
        trading_date = meta.get("run_id") or meta.get("trading_date")
        if not trading_date:
            continue
        latest = None
        try:
            for event in iter_day_events(trading_date, runs_dir=runs_dir):
                if event.get("type") == "day_summary":
                    latest = event
        except FileNotFoundError:
            continue
        if latest is None:
            continue
        strategies = latest.get("strategies") or []
        close_mtm = sum(float(s.get("close_equity") or 0.0) for s in strategies)
        day_pnl = sum(float(s.get("pnl") or 0.0) for s in strategies)
        if not strategies:
            continue
        curve.append(
            {
                "trading_date": str(trading_date),
                "day": latest.get("day"),
                "close_mtm": round(close_mtm, 2),
                "day_pnl": round(day_pnl, 2),
                "tick": latest.get("tick"),
            }
        )
    return curve


def latest_portfolio_event(runs_dir=None, trading_date: Optional[str] = None) -> Optional[dict]:
    """Most recent ``portfolio`` event on the current (or given) live day."""
    if trading_date is None:
        days = list_days(runs_dir=runs_dir)
        if not days:
            return None
        trading_date = days[-1].get("run_id") or days[-1].get("trading_date")
    if not trading_date:
        return None
    latest = None
    try:
        for event in iter_day_events(trading_date, runs_dir=runs_dir):
            if event.get("type") == "portfolio":
                latest = event
    except FileNotFoundError:
        return None
    return latest


def build_live_portfolio_payload(
    simulation=None,
    runs_dir=None,
    trading_date: Optional[str] = None,
    phase: Optional[str] = None,
) -> dict[str, Any]:
    """Assemble GET /live/portfolio body (observation-safe)."""
    curve = equity_curve_from_runs(runs_dir=runs_dir)
    source = "history"
    desk = None
    lifecycle = None

    if simulation is not None:
        desk = desk_aggregate(simulation)
        source = "worker"
        tracker = getattr(simulation, "equity_tracker", None)
        # Prefer freshest emitted portfolio if present for cross-check — worker wins
    else:
        event = latest_portfolio_event(runs_dir=runs_dir, trading_date=trading_date)
        if event is not None:
            desk = {
                "equity": event.get("equity") or {},
                "holdings_by_symbol": event.get("holdings_by_symbol") or [],
                "by_strategy": event.get("by_strategy") or [],
                "sector_breakdown": event.get("sector_breakdown") or [],
                "tick": event.get("tick"),
            }
            lifecycle = event.get("lifecycle_today")
            source = "log"
            trading_date = trading_date or event.get("trading_date")
        else:
            # Fall back to latest day_summary on disk
            days = list_days(runs_dir=runs_dir)
            for meta in reversed(days):
                td = meta.get("run_id") or meta.get("trading_date")
                try:
                    from simulation.day_store import day_summary_event

                    summary = day_summary_event(td, runs_dir=runs_dir)
                    desk = desk_from_day_summary(summary)
                    lifecycle = desk.pop("lifecycle_today", None) or summary.get("lifecycle")
                    trading_date = td
                    source = "day_summary"
                    break
                except FileNotFoundError:
                    continue

    if desk is None:
        desk = {
            "equity": {
                "mtm": None,
                "cash": None,
                "securities_value": None,
                "day_open_mtm": None,
                "day_pnl": None,
                "day_return_pct": None,
            },
            "holdings_by_symbol": [],
            "by_strategy": [],
            "sector_breakdown": [],
            "tick": None,
        }

    # Enrich sector when missing using profiles
    profiles = {}
    try:
        profiles = load_all_profiles()
    except Exception:
        profiles = {}
    for h in desk.get("holdings_by_symbol") or []:
        if not h.get("sector") and h.get("symbol") in profiles:
            h["sector"] = profiles[h["symbol"]].get("sector")
    if not desk.get("sector_breakdown"):
        holdings_with_mv = [
            h for h in (desk.get("holdings_by_symbol") or []) if h.get("market_value") is not None
        ]
        mtm = float((desk.get("equity") or {}).get("mtm") or 0.0)
        desk["sector_breakdown"] = _sector_breakdown(holdings_with_mv, mtm)

    listings_meta = [
        public_slice(p) for p in profiles.values()
    ] if profiles else []

    return {
        "ok": True,
        "seed": None,
        "mode": "live",
        "source": source,
        "label": "Simulated desk aggregate — not a user account",
        "trading_date": trading_date,
        "phase": phase,
        "tick": desk.get("tick"),
        "equity": desk.get("equity"),
        "holdings_by_symbol": desk.get("holdings_by_symbol") or [],
        "by_strategy": desk.get("by_strategy") or [],
        "sector_breakdown": desk.get("sector_breakdown") or [],
        "equity_curve": curve,
        "lifecycle_today": lifecycle,
        "listings_count": len(listings_meta),
    }
