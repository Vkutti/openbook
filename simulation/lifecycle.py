"""Agent equity tracking, daily summaries, and broke-agent policy.

Public surfaces expose **strategy-level** aggregates only (no agent names/ids).
Broke-agent default: periodic **recapitalization** at day close (documented).
Replacement is available as an alternate mode for experiments.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import dataclass, field

from simulation.clock import MINUTES_PER_DAY


# Starter wallets used when recapitalizing (aligned with main.build_traders scales)
RECAP_STARTERS = {
    "MarketMaker": (250_000.0, 12_000),
    "IndexFundTrader": (20_000.0, 50),
    "FairValueTrader": (10_000.0, 40),
    "MomentumTrader": (10_000.0, 40),
    "PersistentTrader": (10_000.0, 40),
    "SentimentTrader": (10_000.0, 40),
    "NewsTrader": (10_000.0, 40),
    "MeanReversionTrader": (10_000.0, 40),
    "BreakoutTrader": (10_000.0, 40),
    "AttentionTrader": (10_000.0, 40),
    "RandomTrader": (5_000.0, 20),
}
DEFAULT_STARTER = (5_000.0, 20)

# Broke if mark-to-market equity falls below this (absolute)
DEFAULT_MIN_EQUITY = 100.0
DEFAULT_MIN_CASH = 1.0


def strategy_name(trader) -> str:
    return type(trader).__name__


def mark_price(simulation, symbol) -> float:
    px = simulation.exchange.get_last_trade_price(symbol)
    if px is not None:
        return float(px)
    prior = simulation.prior_close.get(symbol)
    if prior is not None:
        return float(prior)
    return float(simulation.companies[symbol].fundamental_value)


def trader_equity(trader, prices: dict) -> float:
    px = float(prices.get(getattr(trader, "symbol", None), 0.0) or 0.0)
    return float(trader.money) + int(trader.shares) * px


@dataclass
class EquityTracker:
    """Tracks open/close equity per agent (internal) and strategy (public)."""

    day_index: int = -1
    open_equity: dict = field(default_factory=dict)  # trader_id -> float
    close_equity: dict = field(default_factory=dict)
    # strategy -> list of daily return fractions (for Sharpe)
    strategy_daily_returns: dict = field(default_factory=lambda: defaultdict(list))
    # cumulative per-agent for tests
    agent_day_pnl: list = field(default_factory=list)
    days_closed: int = 0

    def open_day(self, day_index: int, traders, prices: dict):
        self.day_index = int(day_index)
        self.open_equity = {t.trader_id: trader_equity(t, prices) for t in traders}
        self.close_equity = {}

    def close_day(self, traders, prices: dict) -> dict:
        """Return internal agent rows + public strategy aggregates for the day."""
        self.close_equity = {t.trader_id: trader_equity(t, prices) for t in traders}
        by_strategy = defaultdict(
            lambda: {
                "type": None,
                "n_agents": 0,
                "open_equity": 0.0,
                "close_equity": 0.0,
                "pnl": 0.0,
            }
        )
        agent_rows = []
        for t in traders:
            tid = t.trader_id
            o = self.open_equity.get(tid, trader_equity(t, prices))
            c = self.close_equity.get(tid, trader_equity(t, prices))
            pnl = c - o
            ret = (pnl / o) if o > 1e-9 else 0.0
            st = strategy_name(t)
            bucket = by_strategy[st]
            bucket["type"] = st
            bucket["n_agents"] += 1
            bucket["open_equity"] += o
            bucket["close_equity"] += c
            bucket["pnl"] += pnl
            row = {
                "trader_id": str(tid),
                "name": getattr(t, "name", None),
                "type": st,
                "symbol": getattr(t, "symbol", None),
                "open_equity": round(o, 4),
                "close_equity": round(c, 4),
                "pnl": round(pnl, 4),
                "return_pct": round(ret * 100.0, 6),
            }
            agent_rows.append(row)

        strategy_rows = []
        for st, bucket in sorted(by_strategy.items()):
            o = bucket["open_equity"]
            pnl = bucket["pnl"]
            ret = (pnl / o) if o > 1e-9 else 0.0
            self.strategy_daily_returns[st].append(ret)
            strategy_rows.append(
                {
                    "type": st,
                    "n_agents": bucket["n_agents"],
                    "pnl": round(pnl, 4),
                    "return_pct": round(ret * 100.0, 6),
                    "open_equity": round(o, 4),
                    "close_equity": round(bucket["close_equity"], 4),
                }
            )

        self.agent_day_pnl.append(
            {"day": self.day_index, "agents": agent_rows, "strategies": strategy_rows}
        )
        self.days_closed += 1
        return {"agents": agent_rows, "strategies": strategy_rows}

    def sharpe_by_strategy(self) -> dict:
        out = {}
        for st, rets in self.strategy_daily_returns.items():
            if len(rets) < 2:
                out[st] = None
                continue
            mu = sum(rets) / len(rets)
            var = sum((r - mu) ** 2 for r in rets) / (len(rets) - 1)
            if var <= 1e-18:
                out[st] = None
                continue
            out[st] = round(mu / math.sqrt(var) * math.sqrt(252.0), 4)
        return out


@dataclass
class BrokeAgentPolicy:
    """Recapitalize (default) or replace agents that go broke.

    Recapitalization: cancel resting orders, restore starter cash/shares for the
    strategy type. Does not change agent identity or research timing parameters.
    Replacement: instantiate a fresh trader of the same class (experimental).
    """

    mode: str = "recapitalize"  # or "replace"
    min_equity: float = DEFAULT_MIN_EQUITY
    min_cash: float = DEFAULT_MIN_CASH
    recap_log: list = field(default_factory=list)

    def is_broke(self, trader, prices: dict) -> bool:
        eq = trader_equity(trader, prices)
        if eq < self.min_equity:
            return True
        if trader.money < self.min_cash and int(trader.shares) <= 0:
            return True
        return False

    def starter_for(self, trader) -> tuple[float, int]:
        return RECAP_STARTERS.get(strategy_name(trader), DEFAULT_STARTER)

    def apply(self, simulation, prices: dict) -> list:
        """Apply policy at day close. Returns public aggregate actions (no names)."""
        actions = []
        for trader in list(simulation.traders):
            if not self.is_broke(trader, prices):
                continue
            st = strategy_name(trader)
            # Flatten resting risk before reset
            cancelled = simulation.exchange.cancel_trader_orders(trader.trader_id)
            for order in cancelled:
                simulation._refund_order(order)

            if self.mode == "replace":
                new_trader = self._replace_trader(simulation, trader)
                cash, shares = self.starter_for(trader)
                actions.append(
                    {
                        "action": "replace",
                        "type": st,
                        "symbol": getattr(trader, "symbol", None),
                        "new_cash": cash,
                        "new_shares": shares,
                    }
                )
                self.recap_log.append(
                    {
                        "tick": simulation.current_tick,
                        "action": "replace",
                        "type": st,
                        "old_id": str(trader.trader_id),
                        "new_id": str(new_trader.trader_id),
                    }
                )
            else:
                cash, shares = self.starter_for(trader)
                trader.money = float(cash)
                trader.shares = int(shares)
                if hasattr(trader, "target_inventory"):
                    trader.target_inventory = int(shares)
                actions.append(
                    {
                        "action": "recapitalize",
                        "type": st,
                        "symbol": getattr(trader, "symbol", None),
                        "new_cash": cash,
                        "new_shares": shares,
                    }
                )
                self.recap_log.append(
                    {
                        "tick": simulation.current_tick,
                        "action": "recapitalize",
                        "type": st,
                        "trader_id": str(trader.trader_id),
                        "name": getattr(trader, "name", None),
                    }
                )
        return actions

    def _replace_trader(self, simulation, old):
        cls = type(old)
        cash, shares = self.starter_for(old)
        name = getattr(old, "name", None) or f"{cls.__name__}-recap"
        # Most traders: (name, money, shares, orders)
        new = cls(name, cash, shares, 0)
        new.symbol = getattr(old, "symbol", simulation.primary_symbol)
        if hasattr(old, "fv_bias"):
            new.fv_bias = old.fv_bias
        if hasattr(old, "fv_noise"):
            new.fv_noise = getattr(old, "fv_noise", 0.0)
        if hasattr(old, "average_wait"):
            new.average_wait = old.average_wait
        if hasattr(new, "target_inventory"):
            new.target_inventory = shares

        # Swap in lists / map; leave old heap events pointing at old object (harmless)
        idx = simulation.traders.index(old)
        simulation.traders[idx] = new
        del simulation.trader_map[old.trader_id]
        simulation.trader_map[new.trader_id] = new
        return new


def _ohlc_from_trades(trades):
    if not trades:
        return None
    prices = [t.price for t in trades]
    qty = [t.quantity for t in trades]
    notional = sum(p * q for p, q in zip(prices, qty))
    volume = sum(qty)
    return {
        "open": prices[0],
        "high": max(prices),
        "low": min(prices),
        "close": prices[-1],
        "volume": volume,
        "vwap": (notional / volume) if volume else None,
        "trade_count": len(trades),
    }


def build_daily_summary(simulation, day_index: int, equity_result=None, lifecycle_actions=None) -> dict:
    """Public daily summary — strategy aggregates only, no agent names."""
    day_start = int(day_index) * MINUTES_PER_DAY
    day_end = day_start + MINUTES_PER_DAY

    symbols = {}
    for sym in simulation.companies:
        day_trades = [
            t
            for t in simulation.exchange.trade_history
            if (t.symbol or simulation.primary_symbol) == sym
            and day_start <= int(t.tick) < day_end
        ]
        ohlc = _ohlc_from_trades(day_trades)
        # Spreads from symbol_series if sampled this day
        spreads = []
        series = simulation.symbol_series.get(sym, {})
        ticks = simulation.fundamental_ticks
        for i, sp in enumerate(series.get("spread") or []):
            if i < len(ticks) and day_start <= ticks[i] < day_end and sp is not None:
                mid = series["mid"][i] if i < len(series.get("mid") or []) else None
                if mid and mid > 0 and sp >= 0:
                    spreads.append(sp / mid * 10000.0)
        avg_spread_bps = float(sum(spreads) / len(spreads)) if spreads else None
        if ohlc is None:
            last = mark_price(simulation, sym)
            ohlc = {
                "open": last,
                "high": last,
                "low": last,
                "close": last,
                "volume": 0,
                "vwap": last,
                "trade_count": 0,
            }
        symbols[sym] = {
            **ohlc,
            "avg_spread_bps": None if avg_spread_bps is None else round(avg_spread_bps, 2),
            "halts": int(simulation.halt_counts.get(sym, 0)),
        }

    strategies = []
    if equity_result:
        # Attach fill counts from today's tape
        fills = defaultdict(int)
        for t in simulation.exchange.trade_history:
            if not (day_start <= int(t.tick) < day_end):
                continue
            buy = simulation.trader_map.get(t.buy_trader_id)
            sell = simulation.trader_map.get(t.sell_trader_id)
            if buy:
                fills[strategy_name(buy)] += 1
            if sell:
                fills[strategy_name(sell)] += 1
        for row in equity_result["strategies"]:
            strategies.append(
                {
                    **row,
                    "fills": fills.get(row["type"], 0),
                }
            )

    # Aggregate lifecycle without agent identity
    lifecycle = lifecycle_actions or []
    recap_by_type = defaultdict(int)
    for a in lifecycle:
        recap_by_type[a["type"]] += 1

    summary = {
        "day": int(day_index),
        "symbols": symbols,
        "strategies": strategies,
        "sharpe_by_strategy": simulation.equity_tracker.sharpe_by_strategy()
        if getattr(simulation, "equity_tracker", None)
        else {},
        "trade_count": sum(s["trade_count"] for s in symbols.values()),
        "total_fees": round(float(simulation.total_fees), 4),
        "lifecycle": {
            "policy": simulation.broke_policy.mode
            if getattr(simulation, "broke_policy", None)
            else "recapitalize",
            "actions": len(lifecycle),
            "by_type": dict(recap_by_type),
        },
        # Observation contract: never include seed / FV / agent names here
    }
    return summary
