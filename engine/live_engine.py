"""Long-lived live market engine.

Owns exchange state. Driven by an injectable Clock.
Does not run inside HTTP request handlers.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta

from exchange.exchange import Exchange
from exchange.enums import OrderType, Side
from exchange.order import Order
from exchange.ticks import round_to_tick
from exchange.market_state import MarketState
from engine.session_controller import SessionController
from simulation.clock import Clock, RealClock
from simulation.session import SessionPhase, allows_matching, allows_new_orders


class LiveEngine:
    def __init__(
        self,
        exchange: Exchange,
        traders: list,
        companies: dict,
        clock: Clock | None = None,
        fee_rate: float = 0.001,
        min_act_sec: float = 0.1,
        max_act_sec: float = 2.0,
        seed: int | None = None,
        session_mode: str = "always_open",
    ):
        if seed is not None:
            random.seed(seed)
        self.clock = clock or RealClock()
        self.exchange = exchange
        self.exchange.fee_rate = fee_rate
        self.fee_rate = fee_rate
        self.traders = list(traders)
        self.trader_map = {t.trader_id: t for t in self.traders}
        self.companies = dict(companies)
        self.min_act_sec = min_act_sec
        self.max_act_sec = max_act_sec
        self.session = SessionController(self.clock, mode=session_mode)
        self.seq = 0
        self.total_fees = 0.0
        self.trade_log = []
        self._wake_at = {}
        self._tape = []  # public tape rows (newest last)

        for sym, company in self.companies.items():
            self.exchange.list_symbol(company.symbol)
            if not getattr(company, "symbol", None):
                company.symbol = sym

        now = self.clock.now()
        for trader in self.traders:
            if not getattr(trader, "symbol", None):
                trader.symbol = next(iter(self.companies))
            delay = random.uniform(self.min_act_sec, self.max_act_sec)
            self._wake_at[trader.trader_id] = now + timedelta(seconds=delay)

        self.session.poll()
        self.reference_prices = {
            s: c.fundamental_value for s, c in self.companies.items()
        }

    @property
    def phase(self) -> SessionPhase:
        return self.session.phase

    def _tick_id(self) -> int:
        return self.seq

    def _schedule_next(self, trader):
        delay = random.uniform(self.min_act_sec, self.max_act_sec)
        self._wake_at[trader.trader_id] = self.clock.now() + timedelta(seconds=delay)

    def _refund_order(self, order):
        trader = self.trader_map.get(order.trader_id)
        if trader is None:
            return
        if order.side == Side.BUY and order.reserved_cash > 0:
            trader.money += order.reserved_cash
            order.reserved_cash = 0.0
        elif order.side == Side.SELL and order.reserved_shares > 0:
            trader.shares += order.reserved_shares
            order.reserved_shares = 0

    def _process_trade(self, trade):
        buyer = self.trader_map[trade.buy_trader_id]
        seller = self.trader_map[trade.sell_trader_id]
        value = trade.price * trade.quantity
        fee = value * self.fee_rate
        cost = value + fee
        release = trade.buyer_reservation_release
        if release + 1e-9 < cost:
            raise RuntimeError(f"under-collateralized buy: {release} < {cost}")
        buyer.money += release - cost
        buyer.shares += trade.quantity
        seller.money += value - fee
        self.total_fees += fee * 2
        self.trade_log.append(trade)
        buy_t = self.trader_map.get(trade.buy_trader_id)
        sell_t = self.trader_map.get(trade.sell_trader_id)
        self._tape.append(
            {
                "tick": self._tick_id(),
                "ts": self.clock.now().isoformat(),
                "symbol": trade.symbol,
                "price": trade.price,
                "quantity": trade.quantity,
                "buy_type": type(buy_t).__name__ if buy_t else None,
                "sell_type": type(sell_t).__name__ if sell_t else None,
            }
        )
        if len(self._tape) > 500:
            self._tape = self._tape[-500:]
        sym = trade.symbol
        if sym in self.companies:
            self.companies[sym].update_market_stats(trade.price)
            self.reference_prices[sym] = trade.price

    def build_market_state(self, symbol, trader=None) -> MarketState:
        book = self.exchange.get_book(symbol)
        company = self.companies[symbol]
        bid = book.get_best_bid()
        ask = book.get_best_ask()
        mid = 0.5 * (bid + ask) if bid is not None and ask is not None else None
        return MarketState(
            best_bid=bid,
            best_ask=ask,
            last_trade_price=book.get_last_trade_price(),
            spread=book.get_spread(),
            recent_prices=book.recent_prices,
            current_tick=self._tick_id(),
            fundamental_price=max(
                0.01,
                company.fundamental_value
                * (1.0 + (getattr(trader, "fv_bias", 0.0) if trader else 0.0)),
            ),
            volume=book.current_volume,
            company=None,
            recent_events=[],
            symbol=symbol,
            sentiment_value=company.sentiment.value,
            halted=False,
            session_phase=self.phase.value,
            flow_multiplier=1.0,
            risk_free_rate=0.05,
            bid_depth=book.get_depth(Side.BUY, 5),
            ask_depth=book.get_depth(Side.SELL, 5),
            liquidity_stress=1.0,
            sector=company.industry,
            time_label=self.clock.now().strftime("%H:%M:%S"),
        )

    def submit_action(self, trader, decision):
        phase = self.phase
        if not allows_new_orders(phase):
            return
        symbol = getattr(trader, "symbol", None) or next(iter(self.companies))
        match_ok = allows_matching(phase)
        if decision.type == OrderType.MARKET and not match_ok:
            return

        book = self.exchange.get_book(symbol)
        tick_size = self.exchange.tick_size
        order = Order(
            trader.trader_id, decision.side, decision.price, decision.quantity, decision.type
        )
        order.placed_tick = self._tick_id()
        order.timestamp = self._tick_id()
        # Wall-clock TTL ~ order_ttl interpreted as seconds when live
        ttl = getattr(trader, "order_ttl", 60)
        order.expiration_tick = self._tick_id() + max(1, int(ttl))
        order.symbol = symbol

        if decision.type == OrderType.MARKET and decision.side == Side.BUY:
            ask = book.get_best_ask()
            if ask is None:
                return
            order.price = round_to_tick(ask * 1.05, tick_size)
        elif decision.type == OrderType.MARKET and decision.side == Side.SELL:
            if book.get_best_bid() is None:
                return
            order.price = tick_size
        else:
            order.price = round_to_tick(decision.price, tick_size)

        if decision.side == Side.BUY:
            reserved = order.price * order.quantity * (1.0 + self.fee_rate)
            if trader.money < reserved:
                return
            trader.money -= reserved
            order.reserved_cash = reserved
        else:
            if trader.shares < order.quantity:
                return
            trader.shares -= order.quantity
            order.reserved_shares = order.quantity

        trades, cancelled = self.exchange.submit_order(
            order, self._tick_id(), symbol=symbol, allow_match=match_ok
        )
        for trade in trades:
            self._process_trade(trade)
        for cancelled_order in cancelled:
            self._refund_order(cancelled_order)

    def _act_trader(self, trader):
        state = self.build_market_state(trader.symbol, trader=trader)
        actions = trader.decide_action(state)
        if actions is None:
            return
        if not isinstance(actions, list):
            actions = [actions]
        for action in actions:
            self.submit_action(trader, action)

    def step(self) -> SessionPhase:
        """One engine step: poll session, wake due agents, expire orders."""
        self.seq += 1
        phase = self.session.poll()
        now = self.clock.now()

        if phase == SessionPhase.CLOSED:
            return phase

        for trader in self.traders:
            wake = self._wake_at.get(trader.trader_id)
            if wake is None or now < wake:
                continue
            self._act_trader(trader)
            self._schedule_next(trader)

        for order in self.exchange.cancel_expired_orders(self._tick_id()):
            self._refund_order(order)

        return phase

    def run_for(self, seconds: float, step_sec: float = 0.05):
        """Advance the clock by ``seconds`` (wall or manual), stepping the engine."""
        end = self.clock.now() + timedelta(seconds=seconds)
        while self.clock.now() < end:
            self.step()
            self.clock.sleep(step_sec)

    def snapshot(self, symbol=None):
        symbol = symbol or next(iter(self.companies))
        state = self.build_market_state(symbol)
        return {
            "phase": self.phase.value,
            "now": self.clock.now().isoformat(),
            "symbol": symbol,
            "best_bid": state.best_bid,
            "best_ask": state.best_ask,
            "last": state.last_trade_price,
            "bid_depth": state.bid_depth,
            "ask_depth": state.ask_depth,
            "trade_count": len(self.trade_log),
            "seq": self.seq,
        }

    def strategy_stats(self):
        stats = {}
        for row in self._tape:
            qty = int(row.get("quantity") or 0)
            notional = float(row.get("price") or 0) * qty
            for role, key in (("buy_type", "buys"), ("sell_type", "sells")):
                name = row.get(role) or "Unknown"
                bucket = stats.setdefault(
                    name,
                    {
                        "type": name,
                        "trades": 0,
                        "buys": 0,
                        "sells": 0,
                        "volume": 0,
                        "notional": 0.0,
                    },
                )
                bucket["trades"] += 1
                bucket[key] += 1
                bucket["volume"] += qty
                bucket["notional"] += notional
        return sorted(stats.values(), key=lambda r: r["trades"], reverse=True)

    def public_view(self, tape_limit: int = 50):
        """Observation-contract snapshot shaped like replay ``snapshot_at``."""
        books = {}
        for sym, company in self.companies.items():
            state = self.build_market_state(sym)
            mid = None
            if state.best_bid is not None and state.best_ask is not None:
                mid = 0.5 * (state.best_bid + state.best_ask)
            books[sym] = {
                "best_bid": state.best_bid,
                "best_ask": state.best_ask,
                "mid": mid,
                "last": state.last_trade_price,
                "spread": state.spread,
                "volume": state.volume,
                "bid_depth": state.bid_depth,
                "ask_depth": state.ask_depth,
                "halted": False,
                "session_phase": self.phase.value,
                "liquidity_stress": 1.0,
                "imbalance": 0.0,
                "sentiment": company.sentiment.value,
                "sector": company.industry,
                "time_label": state.time_label,
            }
        tape = list(reversed(self._tape[-tape_limit:]))
        return {
            "mode": "live",
            "tick": self.seq,
            "now": self.clock.now().isoformat(),
            "phase": self.phase.value,
            "session_mode": self.session.mode,
            "symbols": list(self.companies.keys()),
            "books": books,
            "tape": tape,
            "headlines": [],
            "strategies": self.strategy_stats(),
            "flow_multiplier": 1.0,
            "risk_free_rate": 0.05,
        }
