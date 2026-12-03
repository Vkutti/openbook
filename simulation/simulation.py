from exchange.exchange import Exchange
from exchange.market_state import MarketState, PublicHeadline
from traders.market_maker import MarketMaker

from exchange.order import Order
from exchange.enums import Side, OrderType
from exchange.ticks import round_to_tick

from company.company import Company
from company.news_event import generate_news_event, apply_news_event
from company.social_event import generate_social_event, apply_social_event
from company.economic_event import (
    generate_economic_event,
    apply_economic_event,
    apply_economic_to_economy,
)
from company.sector_event import generate_sector_event, apply_sector_event
from company.liquidity_event import (
    generate_liquidity_event,
    stress_multiplier_from_event,
    duration_from_event,
)
from company.politics_event import (
    generate_politics_event,
    apply_politics_event,
    apply_politics_to_economy,
)
from company.competition_event import (
    generate_competition_event,
    apply_competition_event,
)
from company.competition import CompetitionGraph
from company.profiles_loader import load_all_profiles
from company.economy import Economy
from simulation.clock import SimClock, MINUTES_PER_DAY
from simulation.events import Event
from simulation.lifecycle import (
    BrokeAgentPolicy,
    EquityTracker,
    build_daily_summary,
    mark_price,
)
from simulation.session import SessionPhase

import random
import heapq
import time


class Simulation:
    def __init__(
        self,
        exchange: Exchange,
        traders: list,
        company: Company = None,
        days: int = 5,
        companies: dict = None,
        verbose=False,
        fee_rate=0.001,
        playback_delay_sec=0.0,
        sample_every_minutes=1,
        economy: Economy = None,
        enable_auctions=True,
        enable_session_prints=None,
        enable_circuit_breakers=True,
        seed=None,
        recorder=None,
        live_mode=False,
        trade_history_limit=10_000,
        event_history_limit=2_000,
        series_limit=MINUTES_PER_DAY * 2,
        session_prints_limit=500,
        broke_policy_mode="recapitalize",
        broke_min_equity=100.0,
        enable_broke_policy=None,
    ):
        self.exchange = exchange
        self.exchange.fee_rate = fee_rate

        self.traders = traders
        self.trader_map = {trader.trader_id: trader for trader in traders}
        self.recorder = recorder
        # live_mode: bounded in-memory retention (batch/offline stays unbounded)
        self.live_mode = bool(live_mode)
        self.trade_history_limit = int(trade_history_limit)
        self.event_history_limit = int(event_history_limit)
        self.series_limit = int(series_limit)
        self.session_prints_limit = int(session_prints_limit)
        self._started = False
        self._finished = False
        # Broke-agent policy defaults ON for live, OFF for seeded batch (preserves pins)
        if enable_broke_policy is None:
            enable_broke_policy = bool(live_mode)
        self.enable_broke_policy = bool(enable_broke_policy)
        self.equity_tracker = EquityTracker()
        self.broke_policy = BrokeAgentPolicy(
            mode=broke_policy_mode,
            min_equity=float(broke_min_equity),
        )
        self.daily_summaries = []
        self._equity_day = None
        self._day_open_marked = False

        if companies is not None:
            self.companies = dict(companies)
        elif company is not None:
            self.companies = {company.symbol: company}
        else:
            raise ValueError("Provide company= or companies=")

        self.company = next(iter(self.companies.values()))
        self.primary_symbol = self.company.symbol
        self.economy = economy or Economy()

        # Profiles / competition graph (optional if tests use ad-hoc companies)
        try:
            self.profiles = load_all_profiles()
        except Exception:
            self.profiles = {
                s: {
                    "symbol": s,
                    "name": c.name,
                    "sector": c.industry,
                    "products": [],
                    "rivals": [],
                    "substitutes": [],
                }
                for s, c in self.companies.items()
            }
        # Restrict graph to companies present in this sim
        active_profiles = {
            s: self.profiles[s] for s in self.companies if s in self.profiles
        }
        for s, c in self.companies.items():
            if s not in active_profiles:
                active_profiles[s] = {
                    "symbol": s,
                    "name": c.name,
                    "sector": c.industry,
                    "products": [],
                    "rivals": [],
                    "substitutes": [],
                }
        self.competition = CompetitionGraph(active_profiles)

        for sym, comp in self.companies.items():
            self.exchange.list_symbol(comp.symbol)
            if sym != comp.symbol:
                self.companies[comp.symbol] = comp
            if not getattr(comp, "style", None) and sym in self.profiles:
                comp.style = self.profiles[sym].get("style", "cyclical")
            comp.apply_economy(self.economy)

        self.seed = seed
        for trader in self.traders:
            if not getattr(trader, "symbol", None):
                trader.symbol = self.primary_symbol
            if not hasattr(trader, "fv_bias"):
                trader.fv_bias = random.gauss(0, 0.02)
            if not hasattr(trader, "fv_noise"):
                trader.fv_noise = 0.0

        self.days = int(days)
        self.total_minutes = SimClock.total_minutes(self.days)
        self.ticks = self.total_minutes
        self.current_tick = 0
        self.clock = SimClock(0)

        self.verbose = verbose
        self.fee_rate = fee_rate
        self.total_fees = 0.0
        self.playback_delay_sec = playback_delay_sec
        self.sample_every_minutes = max(1, int(sample_every_minutes))
        if enable_session_prints is None:
            enable_session_prints = enable_auctions
        self.enable_session_prints = enable_session_prints
        self.enable_auctions = enable_session_prints
        self.enable_circuit_breakers = enable_circuit_breakers

        self.bid_data = []
        self.ask_data = []
        self.mid_data = []
        self.spread_data = []
        self.fundamental_price_data = []
        self.true_fundamental_data = []
        self.volume_data = []
        self.last_trade_price_data = []

        self.revenue_data = []
        self.earnings_data = []
        self.book_value_data = []
        self.company_cash_data = []
        self.debt_data = []

        self.fundamental_ticks = []
        self.time_hours = []
        self.time_days = []
        self.time_labels = []

        self.event_queue = []
        self._event_seq = 0  # plain int — pickle-safe (itertools.count deprecated)
        self.previous_tick = 0

        self.company_update_interval = MINUTES_PER_DAY
        self.sentiment_update_interval = 15
        self.news_interval = (MINUTES_PER_DAY * 3) // 2
        self.social_interval = MINUTES_PER_DAY // 2
        self.economic_interval = MINUTES_PER_DAY * 5
        self.sector_interval = MINUTES_PER_DAY * 4
        self.liquidity_interval = MINUTES_PER_DAY * 3
        self.politics_interval = MINUTES_PER_DAY * 3
        self.competition_interval = MINUTES_PER_DAY * 2
        self.event_retention_ticks = MINUTES_PER_DAY
        self.flow_update_interval = 60
        self.news_sample_k = 4
        self.social_sample_k = 4
        # Corporate earnings windows: symbol -> absolute tick of next window center
        self.earnings_windows = {}
        self._init_earnings_windows()
        # Macro calendar slots within each day (session minutes)
        self.macro_slots = [
            (30, "open_bias"),
            (120, "jobs"),
            (180, "midday"),
            (240, "cpi"),
            (300, "fomc"),
            (330, "gdp"),
        ]
        self._fired_macro_slots = set()

        self.next_company_update = self.company_update_interval - 1
        self.next_sentiment_update = self.sentiment_update_interval
        self.next_news_event = random.randint(60, max(61, self.news_interval))
        self.next_social_event = random.randint(30, max(31, self.social_interval))
        self.next_economic_event = random.randint(120, max(121, self.economic_interval))
        self.next_sector_event = random.randint(90, max(91, self.sector_interval))
        self.next_liquidity_event = random.randint(80, max(81, self.liquidity_interval))
        self.next_politics_event = random.randint(100, max(101, self.politics_interval))
        self.next_competition_event = random.randint(70, max(71, self.competition_interval))
        self.next_flow_update = self.flow_update_interval
        self._liquidity_recover_pending = False
        # Wall-clock live desk: keep a Bloomberg-style headline cadence even when
        # 1 sim tick = 1 wall minute (always_open). Batch/offline intervals stay as above.
        self._live_desk_event_idx = 0
        self._last_live_desk_event_wall = 0.0
        self.live_desk_event_every_sec = 8.0
        if self.live_mode:
            self.apply_live_event_cadence()

        self.recent_events = []
        self.event_history = []
        self._last_sample_minute = -1

        self.prior_close = {s: c.fundamental_value for s, c in self.companies.items()}
        self.breaker_ref = {s: c.fundamental_value for s, c in self.companies.items()}
        self.halted_until = {s: -1 for s in self.companies}
        self.halt_cooldown_until = {s: -1 for s in self.companies}
        self.halt_counts = {s: 0 for s in self.companies}
        self.session_prints = []
        self.auction_prints = self.session_prints
        self.breaker_band = 0.07
        self.breaker_halt_minutes = 15
        self.breaker_cooldown_minutes = 30
        self.breaker_ref_alpha = 0.05
        self._last_print_day = -1
        self._close_print_done_day = -1
        self.liquidity_stress = 1.0
        self.liquidity_stress_until = -1
        self.symbol_series = {
            s: {"bid": [], "ask": [], "mid": [], "last": [], "fv": [], "spread": []}
            for s in self.companies
        }
        # Live desk: rotating pulse cursor + symbols touched since last publish
        self._pulse_idx = 0
        self._dirty_symbols = set()
        self.live_seq = 0

    def _next_event_id(self):
        # Match former itertools.count() sequence: 0, 1, 2, ...
        n = self._event_seq
        self._event_seq += 1
        return n

    def _init_earnings_windows(self):
        self.earnings_windows = {}
        symbols = list(self.companies.keys())
        for i, sym in enumerate(symbols):
            # Stagger windows across the run (~every 5–8 days per name)
            center = random.randint(MINUTES_PER_DAY, max(MINUTES_PER_DAY + 1, self.total_minutes // 2))
            center += (i * MINUTES_PER_DAY) // max(1, len(symbols) // 4)
            self.earnings_windows[sym] = center

    def _in_earnings_window(self, symbol, half_width=MINUTES_PER_DAY):
        center = self.earnings_windows.get(symbol)
        if center is None:
            return False
        return abs(self.current_tick - center) <= half_width

    def _sample_companies(self, k):
        companies = list(self.companies.values())
        if not companies:
            return []
        k = min(k, len(companies))
        # Bias toward names in earnings windows
        weighted = []
        for c in companies:
            w = 3 if self._in_earnings_window(c.symbol) else 1
            weighted.extend([c] * w)
        picked = []
        while len(picked) < k and weighted:
            choice = random.choice(weighted)
            if choice not in picked:
                picked.append(choice)
            # prevent infinite loop on tiny universes
            if len(picked) >= len(companies):
                break
        return picked

    def _profile_product(self, symbol):
        profile = self.profiles.get(symbol) or {}
        products = profile.get("products") or []
        return random.choice(products) if products else None

    def _book(self, symbol=None):
        return self.exchange.get_book(symbol or self.primary_symbol)

    def _company_for(self, symbol=None):
        return self.companies[symbol or self.primary_symbol]

    def _session_phase(self):
        """Batch-sim phase mapped onto the live SessionPhase vocabulary."""
        sm = self.clock.session_minute
        if self.enable_session_prints and sm == 0:
            return SessionPhase.OPENING_AUCTION.value
        if self.enable_session_prints and sm == MINUTES_PER_DAY - 1:
            return SessionPhase.CLOSING.value
        return SessionPhase.CONTINUOUS.value

    def _is_halted(self, symbol):
        return self.current_tick < self.halted_until.get(symbol, -1)

    def _refund_order(self, order):
        trader = self.trader_map.get(order.trader_id)
        if trader is None:
            return
        if order.side == Side.BUY:
            if order.reserved_cash > 0:
                trader.money += order.reserved_cash
                order.reserved_cash = 0.0
        else:
            if order.reserved_shares > 0:
                qty = order.reserved_shares
                order.reserved_shares = 0
                sym = getattr(order, "symbol", None) or getattr(trader, "symbol", None)
                by_sym = getattr(trader, "shares_by_symbol", None)
                if isinstance(by_sym, dict) and sym:
                    by_sym[sym] = int(by_sym.get(sym) or 0) + int(qty)
                    if getattr(trader, "symbol", None) == sym:
                        trader.shares = int(by_sym.get(sym) or 0)
                else:
                    trader.shares += qty
        if hasattr(trader, "mark_paper_dirty"):
            trader.mark_paper_dirty()

    def _refund_all_resting(self):
        for trader in self.traders:
            for order in self.exchange.cancel_trader_orders(trader.trader_id):
                self._refund_order(order)

    def _public_events_for(self, symbol):
        company = self._company_for(symbol)
        out = []
        for e in self.recent_events:
            if e.source == "sector":
                if e.sector != company.industry:
                    continue
            elif e.source in ("liquidity", "economic"):
                pass
            elif e.source == "politics":
                if e.symbol is not None and e.symbol != symbol:
                    if e.sector and e.sector != company.industry:
                        continue
                    if e.sector is None and e.kind in ("antitrust_probe", "subsidy_grant"):
                        continue
                elif e.sector and e.symbol is None and e.sector != company.industry:
                    # sector-tagged politics without a single symbol: show to that sector
                    pass
            elif e.symbol is not None and e.symbol != symbol:
                continue
            out.append(
                PublicHeadline(
                    tick=e.tick,
                    kind=e.kind,
                    source=e.source,
                    headline=e.headline,
                    symbol=e.symbol,
                    sign=e.sign,
                    intensity=e.intensity,
                    sector=getattr(e, "sector", None),
                )
            )
        return out

    def _current_liquidity_stress(self):
        if self.current_tick >= self.liquidity_stress_until:
            self.liquidity_stress = 1.0
        return self.liquidity_stress

    def _step_fv_noise(self, trader):
        if trader is None:
            return 0.0
        noise = getattr(trader, "fv_noise", 0.0)
        noise += 0.02 * (0.0 - noise) + random.gauss(0, 0.0015)
        noise = max(-0.05, min(0.05, noise))
        trader.fv_noise = noise
        return noise

    def _estimate_fv(self, company, trader=None):
        bias = getattr(trader, "fv_bias", 0.0) if trader is not None else 0.0
        noise = self._step_fv_noise(trader) if trader is not None else 0.0
        return max(0.01, company.fundamental_value * (1.0 + bias + noise))

    def build_market_state(self, symbol=None, trader=None):
        symbol = symbol or self.primary_symbol
        book = self._book(symbol)
        company = self._company_for(symbol)
        self.clock.advance_to(self.current_tick)
        hist = company.sentiment.history[-50:]

        bid = book.get_best_bid()
        ask = book.get_best_ask()
        imbalance = 0.0
        if bid is not None and ask is not None:
            buy_depth = sum(o.remaining_quantity for o in book.order_book[Side.BUY].get(bid, []))
            sell_depth = sum(o.remaining_quantity for o in book.order_book[Side.SELL].get(ask, []))
            denom = buy_depth + sell_depth
            imbalance = (buy_depth - sell_depth) / denom if denom else 0.0

        return MarketState(
            best_bid=bid,
            best_ask=ask,
            last_trade_price=book.get_last_trade_price(),
            spread=book.get_spread(),
            recent_prices=book.recent_prices,
            current_tick=self.current_tick,
            fundamental_price=self._estimate_fv(company, trader),
            volume=book.current_volume,
            company=None,
            recent_events=self._public_events_for(symbol),
            clock=SimClock(self.current_tick),
            time_label=self.clock.label(),
            symbol=symbol,
            sentiment_value=company.sentiment.value,
            sentiment_history=hist,
            imbalance=imbalance,
            halted=self._is_halted(symbol),
            session_phase=self._session_phase(),
            flow_multiplier=self.economy.flow_multiplier,
            risk_free_rate=self.economy.risk_free_rate,
            bid_depth=book.get_depth(Side.BUY, levels=5),
            ask_depth=book.get_depth(Side.SELL, levels=5),
            liquidity_stress=self._current_liquidity_stress(),
            sector=company.industry,
        )

    def process_trade(self, trade):
        buyer = self.trader_map[trade.buy_trader_id]
        seller = self.trader_map[trade.sell_trader_id]

        value = trade.price * trade.quantity
        fee = value * self.fee_rate
        cost = value + fee

        release = trade.buyer_reservation_release
        if release + 1e-9 < cost:
            raise RuntimeError(
                f"under-collateralized buy: release={release:.6f} cost={cost:.6f}"
            )

        buyer.money += release - cost
        buyer.shares += trade.quantity
        if buyer.money < -1e-6:
            raise RuntimeError(f"buyer cash negative: {buyer.money}")

        seller.money += value - fee
        self.total_fees += fee * 2

        symbol = trade.symbol or self.primary_symbol
        trade.symbol = symbol
        if self.recorder is not None:
            self.recorder.record_trade(
                trade,
                buy_type=type(buyer).__name__,
                sell_type=type(seller).__name__,
            )
        self._company_for(symbol).update_market_stats(trade.price)
        self._update_breaker_ref(symbol, trade.price)
        self._maybe_halt(symbol, trade.price)
        if self.live_mode:
            self._dirty_symbols.add(symbol)

    def _update_breaker_ref(self, symbol, price):
        prev = self.breaker_ref.get(symbol, price)
        a = self.breaker_ref_alpha
        self.breaker_ref[symbol] = (1.0 - a) * prev + a * price

    def _maybe_halt(self, symbol, price):
        if not self.enable_circuit_breakers:
            return
        if self._is_halted(symbol):
            return
        if self.current_tick < self.halt_cooldown_until.get(symbol, -1):
            return
        ref = self.breaker_ref.get(symbol) or price
        if ref <= 0:
            return
        move = abs(price / ref - 1.0)
        if move >= self.breaker_band:
            self.halted_until[symbol] = self.current_tick + self.breaker_halt_minutes
            self.halt_cooldown_until[symbol] = (
                self.halted_until[symbol] + self.breaker_cooldown_minutes
            )
            self.halt_counts[symbol] = self.halt_counts.get(symbol, 0) + 1
            self.breaker_ref[symbol] = price
            if self.recorder is not None:
                self.recorder.record_halt(
                    self.current_tick,
                    symbol,
                    self.halted_until[symbol],
                    price=price,
                )
            cancelled = []
            for trader in self.traders:
                if getattr(trader, "symbol", None) == symbol:
                    cancelled.extend(
                        self.exchange.cancel_trader_orders(trader.trader_id, symbol=symbol)
                    )
            for order in cancelled:
                self._refund_order(order)

    def submit_action(self, trader, decision, current_tick):
        symbol = getattr(trader, "symbol", self.primary_symbol)
        if self._is_halted(symbol):
            return
        if (
            self._session_phase() != SessionPhase.CONTINUOUS.value
            and decision.type == OrderType.MARKET
        ):
            return

        book = self._book(symbol)
        tick_size = self.exchange.tick_size

        order = Order(trader.trader_id, decision.side, decision.price, decision.quantity, decision.type)
        order.placed_tick = current_tick
        order.timestamp = current_tick
        order.expiration_tick = current_tick + trader.order_ttl
        order.symbol = symbol

        if decision.type == OrderType.MARKET and decision.side == Side.BUY:
            ask = book.get_best_ask()
            if ask is None:
                return
            order.price = round_to_tick(ask * 1.05, tick_size)
        elif decision.type == OrderType.MARKET and decision.side == Side.SELL:
            bid = book.get_best_bid()
            if bid is None:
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

        trades, cancelled = self.exchange.submit_order(order, current_tick, symbol=symbol)

        for trade in trades:
            self.process_trade(trade)

        for cancelled_order in cancelled:
            self._refund_order(cancelled_order)

        if self.verbose:
            print(
                f"{self.clock.label()}: {trader.name}: "
                f"{decision.side.name} {decision.quantity} @ {decision.price} [{symbol}]"
            )

    @staticmethod
    def _trim_list(values, limit):
        if limit is None or limit <= 0:
            return
        overflow = len(values) - limit
        if overflow > 0:
            del values[:overflow]

    def _trim_live_buffers(self):
        """Bound unbounded lists when running as a long-lived live process."""
        if not self.live_mode:
            return
        self._trim_list(self.exchange.trade_history, self.trade_history_limit)
        for book in self.exchange.books.values():
            self._trim_list(book.trade_history, self.trade_history_limit)
            self._trim_list(book.recent_prices, 1000)
        self._trim_list(self.event_history, self.event_history_limit)
        self._trim_list(self.session_prints, self.session_prints_limit)
        for series in self.symbol_series.values():
            for key in series:
                self._trim_list(series[key], self.series_limit)
        for attr in (
            "bid_data",
            "ask_data",
            "mid_data",
            "spread_data",
            "fundamental_price_data",
            "true_fundamental_data",
            "volume_data",
            "last_trade_price_data",
            "revenue_data",
            "earnings_data",
            "book_value_data",
            "company_cash_data",
            "debt_data",
            "fundamental_ticks",
            "time_hours",
            "time_days",
            "time_labels",
        ):
            self._trim_list(getattr(self, attr), self.series_limit)

    def initialize_events(self):
        self.event_queue.clear()
        self._event_seq = 0
        self.total_fees = 0.0
        self.current_tick = 0
        self.clock.advance_to(0)
        self._last_sample_minute = -1
        self._last_print_day = -1
        self._close_print_done_day = -1
        self.session_prints.clear()
        self.daily_summaries.clear()
        self._equity_day = None
        self._day_open_marked = False
        self.broke_policy.recap_log.clear()
        self.equity_tracker = EquityTracker()

        for company in self.companies.values():
            company.sentiment.set(0.0)
            company.apply_economy(self.economy)

        self.prior_close = {s: c.fundamental_value for s, c in self.companies.items()}
        self.breaker_ref = {s: c.fundamental_value for s, c in self.companies.items()}
        self.halted_until = {s: -1 for s in self.companies}
        self.halt_cooldown_until = {s: -1 for s in self.companies}
        for series in self.symbol_series.values():
            for key in series:
                series[key].clear()

        self.recent_events.clear()
        self.event_history.clear()

        self.next_company_update = self.company_update_interval - 1
        self.next_sentiment_update = self.sentiment_update_interval
        self.next_news_event = random.randint(60, max(61, self.news_interval))
        self.next_social_event = random.randint(30, max(31, self.social_interval))
        self.next_economic_event = random.randint(120, max(121, self.economic_interval))
        self.next_sector_event = random.randint(90, max(91, self.sector_interval))
        self.next_liquidity_event = random.randint(80, max(81, self.liquidity_interval))
        self.next_politics_event = random.randint(100, max(101, self.politics_interval))
        self.next_competition_event = random.randint(70, max(71, self.competition_interval))
        self.next_flow_update = self.flow_update_interval
        self.liquidity_stress = 1.0
        self.liquidity_stress_until = -1
        self._liquidity_recover_pending = False
        self._fired_macro_slots = set()
        self._init_earnings_windows()

        for trader in self.traders:
            first_tick = random.randint(0, 5)
            heapq.heappush(
                self.event_queue,
                Event(first_tick, self._next_event_id(), trader),
            )

    def _prune_recent_events(self):
        cutoff = self.current_tick - self.event_retention_ticks
        self.recent_events = [e for e in self.recent_events if e.tick >= cutoff]

    def _fire_market_event(self, event, company=None, rival_company=None):
        company = company or self.company
        if event.source == "news":
            apply_news_event(company, event)
        elif event.source == "social":
            apply_social_event(company, event, economy=self.economy)
        elif event.source == "economic":
            for c in self.companies.values():
                apply_economic_event(c, event)
            apply_economic_to_economy(self.economy, event)
            for c in self.companies.values():
                c.apply_economy(self.economy)
        elif event.source == "sector":
            for c in self.companies.values():
                if c.industry == event.sector:
                    apply_sector_event(c, event)
        elif event.source == "liquidity":
            self.liquidity_stress = stress_multiplier_from_event(event)
            self.liquidity_stress_until = self.current_tick + duration_from_event(event)
            if event.kind == "liquidity_dryup":
                self._liquidity_recover_pending = True
            elif event.kind in ("liquidity_flood", "liquidity_recover"):
                self._liquidity_recover_pending = False
        elif event.source == "politics":
            apply_politics_to_economy(self.economy, event)
            if event.symbol and event.symbol in self.companies:
                apply_politics_event(self.companies[event.symbol], event)
                # Peers in same sector get a milder echo
                for c in self.companies.values():
                    if c.symbol != event.symbol and c.industry == event.sector:
                        mild = type(event)(
                            tick=event.tick,
                            kind=event.kind,
                            magnitude=event.magnitude * 0.35,
                            headline=event.headline,
                            source=event.source,
                            symbol=c.symbol,
                            sector=event.sector,
                        )
                        apply_politics_event(c, mild)
            else:
                for c in self.companies.values():
                    if event.sector is None or c.industry == event.sector:
                        apply_politics_event(c, event)
            for c in self.companies.values():
                c.apply_economy(self.economy)
        elif event.source == "competition":
            apply_competition_event(company, event, role="primary")
            if rival_company is not None:
                apply_competition_event(rival_company, event, role="rival")

        self.recent_events.append(event)
        self.event_history.append(event)
        self._prune_recent_events()
        if self.recorder is not None:
            self.recorder.record_headline(event)

    def _run_auction(self, symbol, phase):
        book = self._book(symbol)
        company = self._company_for(symbol)
        trades, clearing, matched_qty = book.execute_midpoint_cross(
            self.current_tick, tick_size=self.exchange.tick_size
        )
        if trades:
            for trade in trades:
                trade.symbol = symbol
                cost = trade.price * trade.quantity * (1.0 + self.fee_rate)
                if trade.buyer_reservation_release + 1e-9 < cost:
                    buyer = self.trader_map.get(trade.buy_trader_id)
                    need = cost - trade.buyer_reservation_release
                    if buyer is not None and buyer.money + 1e-9 >= need:
                        buyer.money -= need
                        trade.buyer_reservation_release = cost
                self.exchange.trade_history.append(trade)
                self.process_trade(trade)
            price = clearing
        else:
            bid = book.get_best_bid()
            ask = book.get_best_ask()
            if bid is None and ask is None:
                price = company.fundamental_value
            elif bid is None:
                price = ask
            elif ask is None:
                price = bid
            else:
                price = 0.5 * (bid + ask)
            price = round_to_tick(price, self.exchange.tick_size)
            book.recent_prices.append(price)
            if len(book.recent_prices) > 1000:
                book.recent_prices.pop(0)
            matched_qty = 0

        company.update_market_stats(price)
        self._update_breaker_ref(symbol, price)
        print_rec = {
            "tick": self.current_tick,
            "symbol": symbol,
            "phase": phase,
            "price": price,
            "volume": matched_qty,
        }
        self.session_prints.append(print_rec)
        if self.recorder is not None:
            self.recorder.record_auction(
                self.current_tick, symbol, phase, price, volume=matched_qty
            )
        if phase == "close":
            self.prior_close[symbol] = price
            self.breaker_ref[symbol] = price

    def _prices_for_marks(self) -> dict:
        return {sym: mark_price(self, sym) for sym in self.companies}

    def _mark_day_open(self):
        day = self.clock.day
        if self._equity_day == day and self._day_open_marked:
            return
        prices = self._prices_for_marks()
        self.equity_tracker.open_day(day, self.traders, prices)
        self._equity_day = day
        self._day_open_marked = True

    def _end_of_day(self, day: int):
        """Equity close, broke-agent policy, public daily summary."""
        prices = self._prices_for_marks()
        if not self._day_open_marked or self._equity_day != day:
            self.equity_tracker.open_day(day, self.traders, prices)
            self._equity_day = day
            self._day_open_marked = True
        equity_result = self.equity_tracker.close_day(self.traders, prices)
        lifecycle_actions = []
        if self.enable_broke_policy:
            lifecycle_actions = self.broke_policy.apply(self, prices)
        summary = build_daily_summary(
            self,
            day,
            equity_result=equity_result,
            lifecycle_actions=lifecycle_actions,
        )
        self.daily_summaries.append(summary)
        if self.recorder is not None and hasattr(self.recorder, "record_day_summary"):
            self.recorder.record_day_summary(self.current_tick, summary)
        self._day_open_marked = False

    def _maybe_run_session_prints(self):
        if not self.enable_session_prints:
            # Still track days when auctions disabled
            day = self.clock.day
            sm = self.clock.session_minute
            if sm == 0:
                self._mark_day_open()
            if sm == MINUTES_PER_DAY - 1 and self._close_print_done_day != day:
                self._end_of_day(day)
                self._close_print_done_day = day
            return
        day = self.clock.day
        sm = self.clock.session_minute
        if sm == 0 and self._last_print_day != day:
            for symbol in self.companies:
                if not self._is_halted(symbol):
                    self._run_auction(symbol, "open")
            self._last_print_day = day
            self._mark_day_open()
        if sm == MINUTES_PER_DAY - 1 and self._close_print_done_day != day:
            for symbol in self.companies:
                if not self._is_halted(symbol):
                    self._run_auction(symbol, "close")
            self._close_print_done_day = day
            self._end_of_day(day)

    def _maybe_run_auctions(self):
        self._maybe_run_session_prints()

    def _process_scheduled_updates(self):
        while self.current_tick >= self.next_company_update:
            for company in self.companies.values():
                company.apply_economy(self.economy)
                company.update()
            self.next_company_update += self.company_update_interval

        while self.current_tick >= self.next_sentiment_update:
            for company in self.companies.values():
                company.sentiment.update()
            self.next_sentiment_update += self.sentiment_update_interval

        while self.current_tick >= self.next_flow_update:
            self.economy.update_flow_regime()
            self.next_flow_update += self.flow_update_interval

        while self.current_tick >= self.next_news_event:
            for company in self._sample_companies(self.news_sample_k):
                event = generate_news_event(
                    self.current_tick,
                    company.name,
                    symbol=company.symbol,
                    product=self._profile_product(company.symbol),
                    prefer_earnings=self._in_earnings_window(company.symbol),
                )
                self._fire_market_event(event, company)
            self.next_news_event += random.randint(
                max(1, self.news_interval // 2),
                self.news_interval * 2,
            )

        while self.current_tick >= self.next_social_event:
            for company in self._sample_companies(self.social_sample_k):
                event = generate_social_event(
                    self.current_tick,
                    company.name,
                    symbol=company.symbol,
                    product=self._profile_product(company.symbol),
                )
                self._fire_market_event(event, company)
            self.next_social_event += random.randint(
                max(1, self.social_interval // 2),
                self.social_interval * 2,
            )

        # Macro calendar slots (day-relative) plus jittered economic interval
        day = self.current_tick // MINUTES_PER_DAY
        session_minute = self.current_tick % MINUTES_PER_DAY
        for slot_min, slot_name in self.macro_slots:
            key = (day, slot_name)
            if key in self._fired_macro_slots:
                continue
            if session_minute >= slot_min:
                event = generate_economic_event(self.current_tick, symbol=None, slot=slot_name)
                self._fire_market_event(event)
                self._fired_macro_slots.add(key)

        while self.current_tick >= self.next_economic_event:
            event = generate_economic_event(self.current_tick, symbol=None)
            self._fire_market_event(event)
            self.next_economic_event += random.randint(
                max(1, self.economic_interval // 2),
                self.economic_interval * 2,
            )

        while self.current_tick >= self.next_sector_event:
            sectors = sorted({c.industry for c in self.companies.values()})
            # Prefer underrepresented recent sectors lightly via random choice
            sector_name = random.choice(sectors)
            event = generate_sector_event(self.current_tick, sector_name)
            self._fire_market_event(event)
            # Occasional cross-sector substitute pressure
            if random.random() < 0.35:
                pair = self.competition.pick_substitute_sectors()
                if pair is not None:
                    boost, pressure = pair
                    if boost != sector_name:
                        self._fire_market_event(
                            generate_sector_event(self.current_tick, boost)
                        )
                    opposite = generate_sector_event(self.current_tick, pressure)
                    # Flip to pressure if it came out positive
                    if opposite.magnitude > 0:
                        opposite.magnitude = -abs(opposite.magnitude)
                        opposite.kind = "sector_slump"
                        opposite.headline = f"{pressure} sector faced competitive pressure from {boost}"
                    self._fire_market_event(opposite)
            self.next_sector_event += random.randint(
                max(1, self.sector_interval // 2),
                self.sector_interval * 2,
            )

        while self.current_tick >= self.next_liquidity_event:
            event = generate_liquidity_event(
                self.current_tick, prefer_recover=self._liquidity_recover_pending
            )
            self._fire_market_event(event)
            self.next_liquidity_event += random.randint(
                max(1, self.liquidity_interval // 2),
                self.liquidity_interval * 2,
            )

        while self.current_tick >= self.next_politics_event:
            target = random.choice(list(self.companies.values())) if random.random() < 0.45 else None
            event = generate_politics_event(
                self.current_tick,
                company=target,
                sector=target.industry if target else None,
            )
            self._fire_market_event(event, target)
            self.next_politics_event += random.randint(
                max(1, self.politics_interval // 2),
                self.politics_interval * 2,
            )

        while self.current_tick >= self.next_competition_event:
            pair = self.competition.pick_rival_pair()
            if pair is not None:
                a, b = pair
                if a in self.companies and b in self.companies:
                    event, rival_sym = generate_competition_event(
                        self.current_tick,
                        self.companies[a].name,
                        self.companies[b].name,
                        a,
                        b,
                        product=self._profile_product(a),
                    )
                    self._fire_market_event(
                        event,
                        self.companies[a],
                        rival_company=self.companies.get(rival_sym),
                    )
            self.next_competition_event += random.randint(
                max(1, self.competition_interval // 2),
                self.competition_interval * 2,
            )

        self._current_liquidity_stress()
        self._maybe_run_session_prints()

    def _record_sample(self):
        if self.current_tick - self._last_sample_minute < self.sample_every_minutes:
            if not self.clock.is_end_of_day:
                return
        self._last_sample_minute = self.current_tick

        self.fundamental_ticks.append(self.current_tick)
        self.time_hours.append(self.clock.to_hours())
        self.time_days.append(self.clock.to_days())
        self.time_labels.append(self.clock.label())

        for symbol, company in self.companies.items():
            state = self.build_market_state(symbol)
            if state.best_bid is not None and state.best_ask is not None:
                mid = (state.best_bid + state.best_ask) / 2
            else:
                mid = None
            series = self.symbol_series[symbol]
            series["bid"].append(state.best_bid)
            series["ask"].append(state.best_ask)
            series["mid"].append(mid)
            series["last"].append(state.last_trade_price)
            series["fv"].append(company.fundamental_value)
            series["spread"].append(state.spread)
            if self.recorder is not None:
                self.recorder.record_bbo(self.current_tick, symbol, state)

        primary = self.symbol_series[self.primary_symbol]
        self.bid_data.append(primary["bid"][-1])
        self.ask_data.append(primary["ask"][-1])
        self.mid_data.append(primary["mid"][-1])
        self.spread_data.append(primary["spread"][-1])
        self.fundamental_price_data.append(primary["fv"][-1])
        self.true_fundamental_data.append(primary["fv"][-1])
        self.volume_data.append(self._book(self.primary_symbol).current_volume)
        self.revenue_data.append(self.company.revenue)
        self.earnings_data.append(self.company.earnings)
        self.book_value_data.append(self.company.book_value)
        self.company_cash_data.append(self.company.money)
        self.debt_data.append(self.company.debt)
        self.last_trade_price_data.append(primary["last"][-1])

    def process_event(self, event):
        self.current_tick = event.tick
        self.clock.advance_to(self.current_tick)

        self._process_scheduled_updates()

        trader = event.trader
        symbol = getattr(trader, "symbol", self.primary_symbol)

        if self._is_halted(symbol):
            wait = max(1, int(random.expovariate(1 / max(trader.average_wait, 1))))
            heapq.heappush(
                self.event_queue,
                Event(self.current_tick + wait, self._next_event_id(), trader),
            )
            self._record_sample()
            return

        if isinstance(trader, MarketMaker) and trader.should_refresh_quotes(self.current_tick):
            cancelled = self.exchange.cancel_trader_orders(trader.trader_id, symbol=symbol)
            for order in cancelled:
                self._refund_order(order)

        market_state = self.build_market_state(symbol, trader=trader)
        actions = trader.decide_action(market_state)

        if actions is not None:
            if not isinstance(actions, list):
                actions = [actions]
            for action in actions:
                self.submit_action(trader, action, self.current_tick)

        wait = max(1, int(random.expovariate(1 / max(trader.average_wait, 1))))
        heapq.heappush(
            self.event_queue,
            Event(self.current_tick + wait, self._next_event_id(), trader),
        )

        expired = self.exchange.cancel_expired_orders(self.current_tick)
        for order in expired:
            self._refund_order(order)

        self._record_sample()
        self._trim_live_buffers()

        if self.playback_delay_sec > 0:
            time.sleep(self.playback_delay_sec)

    def start(self):
        """Begin a run without resetting mid-session state on later advances.

        Calling ``start()`` twice without ``reset()`` is a no-op after the first call.
        """
        if self._started:
            return self
        self.initialize_events()
        self._started = True
        self._finished = False
        return self

    def extend_horizon(self, additional_days=1):
        """Add trading days without clearing books, traders, or the event queue."""
        additional_days = int(additional_days)
        if additional_days <= 0:
            return self
        self.days += additional_days
        self.total_minutes = SimClock.total_minutes(self.days)
        self.ticks = self.total_minutes
        return self

    def set_horizon_days(self, days):
        """Set absolute trading-day horizon (must be >= current day index + 1)."""
        days = int(days)
        if days < 1:
            raise ValueError("days must be >= 1")
        min_days = self.clock.day + 1
        if self._started and days < min_days:
            raise ValueError(
                f"cannot shrink horizon below current day ({days} < {min_days})"
            )
        self.days = days
        self.total_minutes = SimClock.total_minutes(self.days)
        self.ticks = self.total_minutes
        return self

    def drain_dirty_symbols(self):
        dirty = set(self._dirty_symbols)
        self._dirty_symbols.clear()
        return dirty

    def apply_live_event_cadence(self):
        """Compress scheduled headline intervals for live / always_open desks.

        Offline batch keeps multi-day sparsity; the public desk needs news,
        politics, and macro within minutes of open.
        """
        self.news_interval = 5
        self.social_interval = 4
        self.economic_interval = 12
        self.sector_interval = 14
        self.liquidity_interval = 16
        self.politics_interval = 9
        self.competition_interval = 8
        self.news_sample_k = 2
        self.social_sample_k = 2
        self.macro_slots = [
            (1, "open_bias"),
            (6, "jobs"),
            (12, "midday"),
            (20, "cpi"),
            (30, "fomc"),
            (45, "gdp"),
        ]
        tick = max(0, int(self.current_tick or 0))
        self.next_news_event = tick + random.randint(1, 2)
        self.next_social_event = tick + random.randint(1, 2)
        self.next_economic_event = tick + random.randint(2, 4)
        self.next_sector_event = tick + random.randint(3, 5)
        self.next_liquidity_event = tick + random.randint(3, 6)
        self.next_politics_event = tick + random.randint(2, 4)
        self.next_competition_event = tick + random.randint(2, 5)
        self.live_desk_event_every_sec = 8.0
        # Safe for checkpoint-restored sims that predate these fields.
        self._live_desk_event_idx = int(getattr(self, "_live_desk_event_idx", 0) or 0)
        self._last_live_desk_event_wall = float(
            getattr(self, "_last_live_desk_event_wall", 0.0) or 0.0
        )

    def _process_live_desk_events(self):
        """Fire a rotating headline on a wall-clock cadence (independent of sim minutes)."""
        if not self.live_mode:
            return
        if not hasattr(self, "_last_live_desk_event_wall"):
            self.apply_live_event_cadence()
        now = time.monotonic()
        every = float(getattr(self, "live_desk_event_every_sec", 8.0) or 8.0)
        elapsed = now - float(self._last_live_desk_event_wall or 0.0)
        if every > 0 and elapsed < every:
            return
        self._last_live_desk_event_wall = now
        kinds = (
            "news",
            "social",
            "economic",
            "politics",
            "competition",
            "sector",
            "liquidity",
        )
        kind = kinds[self._live_desk_event_idx % len(kinds)]
        self._live_desk_event_idx += 1
        tick = int(self.current_tick or 0)

        if kind == "news":
            for company in self._sample_companies(1):
                event = generate_news_event(
                    tick,
                    company.name,
                    symbol=company.symbol,
                    product=self._profile_product(company.symbol),
                    prefer_earnings=self._in_earnings_window(company.symbol),
                )
                self._fire_market_event(event, company)
        elif kind == "social":
            for company in self._sample_companies(1):
                event = generate_social_event(
                    tick,
                    company.name,
                    symbol=company.symbol,
                    product=self._profile_product(company.symbol),
                )
                self._fire_market_event(event, company)
        elif kind == "economic":
            self._fire_market_event(generate_economic_event(tick, symbol=None))
        elif kind == "politics":
            target = next(iter(self._sample_companies(1)), None)
            if random.random() >= 0.45:
                target = None
            event = generate_politics_event(
                tick,
                company=target,
                sector=target.industry if target else None,
            )
            self._fire_market_event(event, target)
        elif kind == "competition":
            pair = self.competition.pick_rival_pair()
            if pair is None:
                return
            a, b = pair
            if a not in self.companies or b not in self.companies:
                return
            event, rival_sym = generate_competition_event(
                tick,
                self.companies[a].name,
                self.companies[b].name,
                a,
                b,
                product=self._profile_product(a),
            )
            self._fire_market_event(
                event,
                self.companies[a],
                rival_company=self.companies.get(rival_sym),
            )
        elif kind == "sector":
            sectors = sorted({c.industry for c in self.companies.values()})
            if not sectors:
                return
            self._fire_market_event(
                generate_sector_event(tick, random.choice(sectors))
            )
        elif kind == "liquidity":
            self._fire_market_event(
                generate_liquidity_event(
                    tick, prefer_recover=self._liquidity_recover_pending
                )
            )

    def live_pulse(self, max_traders=48):
        """Intra-minute agent activity for the live desk (does not advance sim minutes).

        Keeps BBO/tape moving every wall-clock second while the economic clock
        remains 1 tick = 1 trading minute.
        """
        if not self.live_mode:
            return set()
        if not self._started:
            self.start()
        if self._finished:
            return set()

        self._process_live_desk_events()

        traders = self.traders
        n = len(traders)
        if n == 0:
            return set()

        self.live_seq += 1
        acted = 0
        i = self._pulse_idx % n
        # Prefer refreshing a few MMs each pulse so books stay tight
        mm_budget = max(8, max_traders // 4)
        mm_done = 0

        scanned = 0
        while scanned < n and acted < max_traders:
            trader = traders[i]
            i = (i + 1) % n
            scanned += 1
            is_mm = isinstance(trader, MarketMaker)
            if is_mm:
                if mm_done >= mm_budget and acted > 0:
                    continue
            symbol = getattr(trader, "symbol", self.primary_symbol)
            if self._is_halted(symbol):
                continue

            if is_mm:
                # Allow requote within the same sim minute for live feel
                trader.last_quote_tick = self.current_tick - trader.quote_interval
                cancelled = self.exchange.cancel_trader_orders(trader.trader_id, symbol=symbol)
                for order in cancelled:
                    self._refund_order(order)
                mm_done += 1

            market_state = self.build_market_state(symbol, trader=trader)
            actions = trader.decide_action(market_state)
            if actions is None:
                continue
            if not isinstance(actions, list):
                actions = [actions]
            for action in actions:
                self.submit_action(trader, action, self.current_tick)
            self._dirty_symbols.add(symbol)
            acted += 1

        self._pulse_idx = i
        expired = self.exchange.cancel_expired_orders(self.current_tick)
        for order in expired:
            self._refund_order(order)
            sym = getattr(order, "symbol", None)
            if sym:
                self._dirty_symbols.add(sym)

        return set(self._dirty_symbols)

    def advance_to(self, tick):
        """Process all queued events with ``event.tick <= tick`` (and within horizon).

        Does not refund resting orders or finalize the recorder — call ``finish()``
        when the batch run is complete. Safe to call repeatedly for day rollover.
        """
        if not self._started:
            self.start()
        if self._finished:
            raise RuntimeError("simulation already finished; call reset() to reuse")

        target = int(tick)
        while self.event_queue:
            nxt = self.event_queue[0].tick
            if nxt > target:
                break
            if nxt > self.total_minutes:
                break
            event = heapq.heappop(self.event_queue)
            self.process_event(event)
        return self

    def advance_one_day(self):
        """Advance through the next day boundary (``(day+1) * 390``), extending horizon if needed."""
        if not self._started:
            self.start()
        day = self.current_tick // MINUTES_PER_DAY
        day_end = (day + 1) * MINUTES_PER_DAY
        if self.current_tick >= day_end:
            day_end = (day + 2) * MINUTES_PER_DAY
        if day_end > self.total_minutes:
            need = (day_end + MINUTES_PER_DAY - 1) // MINUTES_PER_DAY - self.days
            self.extend_horizon(max(1, need))
        return self.advance_to(day_end)

    def finish(self):
        """Refund resting orders and finalize recorder. Idempotent."""
        if self._finished:
            return self._result_tuple()
        # Close equity for a partial final day if the close print never ran.
        # Skip a zero-width day that was only opened at the horizon boundary.
        if self._day_open_marked and self._equity_day is not None:
            already = (
                self.daily_summaries
                and self.daily_summaries[-1].get("day") == self._equity_day
            )
            day_start = self._equity_day * MINUTES_PER_DAY
            if not already and self.current_tick > day_start:
                self._end_of_day(self._equity_day)
        self._refund_all_resting()
        if self.recorder is not None:
            self.recorder.finalize(
                {
                    "halt_counts": dict(self.halt_counts),
                    "total_fees": self.total_fees,
                    "trade_count": len(self.exchange.trade_history),
                    "auction_count": len(self.session_prints),
                    "daily_summary_count": len(self.daily_summaries),
                }
            )
        self._finished = True
        return self._result_tuple()

    def _result_tuple(self):
        return (
            self.bid_data,
            self.ask_data,
            self.mid_data,
            self.fundamental_price_data,
            self.spread_data,
            self.volume_data,
            self.last_trade_price_data,
            self.fundamental_ticks,
            self.revenue_data,
            self.earnings_data,
            self.book_value_data,
            self.company_cash_data,
            self.debt_data,
        )

    def run(self):
        """Batch entry point — thin wrapper over start / advance_to / finish.

        Always re-initializes the event queue (same as the former monolithic loop).
        For multi-day continuation without reset, use ``start()`` / ``advance_to()``
        / ``extend_horizon()`` directly instead of ``run()``.
        """
        self._started = False
        self._finished = False
        self.start()
        self.advance_to(self.total_minutes)
        return self.finish()

    def reset(self):
        self._refund_all_resting()
        self._started = False
        self._finished = False
        self.bid_data.clear()
        self.ask_data.clear()
        self.mid_data.clear()
        self.spread_data.clear()
        self.fundamental_price_data.clear()
        self.true_fundamental_data.clear()
        self.volume_data.clear()
        self.last_trade_price_data.clear()
        self.revenue_data.clear()
        self.earnings_data.clear()
        self.book_value_data.clear()
        self.company_cash_data.clear()
        self.debt_data.clear()
        self.fundamental_ticks.clear()
        self.time_hours.clear()
        self.time_days.clear()
        self.time_labels.clear()
        self.session_prints.clear()
        for series in self.symbol_series.values():
            for key in series:
                series[key].clear()

        self.event_queue.clear()
        self._event_seq = 0
        self.current_tick = 0
        self.previous_tick = 0
        self.total_fees = 0.0
        self.clock.advance_to(0)
        self._last_sample_minute = -1
        self._last_print_day = -1
        self._close_print_done_day = -1

        self.recent_events.clear()
        self.event_history.clear()
        self.exchange.clear()
        self.halted_until = {s: -1 for s in self.companies}
        self.halt_cooldown_until = {s: -1 for s in self.companies}
        self.breaker_ref = {s: c.fundamental_value for s, c in self.companies.items()}

        self.next_company_update = self.company_update_interval - 1
        self.next_sentiment_update = self.sentiment_update_interval
        self.next_news_event = random.randint(60, max(61, self.news_interval))
        self.next_social_event = random.randint(30, max(31, self.social_interval))
        self.next_economic_event = random.randint(120, max(121, self.economic_interval))
        self.next_sector_event = random.randint(90, max(91, self.sector_interval))
        self.next_liquidity_event = random.randint(80, max(81, self.liquidity_interval))
        self.next_politics_event = random.randint(100, max(101, self.politics_interval))
        self.next_competition_event = random.randint(70, max(71, self.competition_interval))
        self.next_flow_update = self.flow_update_interval
        self.liquidity_stress = 1.0
        self.liquidity_stress_until = -1
        self._liquidity_recover_pending = False
        self._fired_macro_slots = set()
        self._init_earnings_windows()
