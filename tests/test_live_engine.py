from datetime import datetime

from company.company import Company
from exchange.exchange import Exchange
from exchange.enums import Side, OrderType, OrderStatus
from exchange.order import Order
from engine.live_engine import LiveEngine
from simulation.clock import ManualClock
from simulation.session import EXCHANGE_TZ, SessionPhase
from traders.action import Action
from traders.market_maker import MarketMaker
from traders.random_trader import RandomTrader


def _company():
    return Company(
        "ABC Inc",
        "Technology",
        1e7,
        2e6,
        1e6,
        3.6e6,
        8e6,
        1e6,
        0.5,
        symbol="ABC",
    )


def test_pre_open_accepts_without_matching():
    clock = ManualClock(datetime(2024, 6, 3, 9, 15, tzinfo=EXCHANGE_TZ))
    company = _company()
    mm = MarketMaker("mm", 100000, 1000, 0)
    mm.symbol = "ABC"
    engine = LiveEngine(
        Exchange(),
        [mm],
        {"ABC": company},
        clock=clock,
        seed=1,
        min_act_sec=10,
        max_act_sec=10,
        session_mode="nyse",
    )
    assert engine.session.poll() == SessionPhase.PRE_OPEN

    buy = Action(Side.BUY, 100.0, 5, OrderType.LIMIT)
    sell = Action(Side.SELL, 99.0, 5, OrderType.LIMIT)
    engine.submit_action(mm, buy)
    # second trader for sell side
    other = MarketMaker("mm2", 100000, 1000, 0)
    other.symbol = "ABC"
    engine.traders.append(other)
    engine.trader_map[other.trader_id] = other
    engine.submit_action(other, sell)

    assert engine.trade_log == []
    book = engine.exchange.get_book("ABC")
    assert book.get_best_bid() == 100.0
    assert book.get_best_ask() == 99.0


def test_continuous_matches_crossing_interest():
    clock = ManualClock(datetime(2024, 6, 3, 10, 0, tzinfo=EXCHANGE_TZ))
    company = _company()
    buyer = MarketMaker("buyer", 100000, 0, 0)
    buyer.symbol = "ABC"
    seller = MarketMaker("seller", 100000, 500, 0)
    seller.symbol = "ABC"
    engine = LiveEngine(
        Exchange(),
        [buyer, seller],
        {"ABC": company},
        clock=clock,
        seed=2,
        min_act_sec=60,
        max_act_sec=60,
        session_mode="nyse",
    )
    assert engine.phase == SessionPhase.CONTINUOUS

    engine.submit_action(seller, Action(Side.SELL, 50.0, 10, OrderType.LIMIT))
    engine.submit_action(buyer, Action(Side.BUY, 50.0, 10, OrderType.LIMIT))
    assert len(engine.trade_log) == 1
    assert engine.trade_log[0].quantity == 10
    assert engine.trade_log[0].price == 50.0


def test_allow_match_false_rests_crossed_book():
    exchange = Exchange()
    exchange.list_symbol("ABC")
    buy = Order("b", Side.BUY, 101, 5, OrderType.LIMIT)
    buy.expiration_tick = 100
    sell = Order("s", Side.SELL, 99, 5, OrderType.LIMIT)
    sell.expiration_tick = 100
    exchange.submit_order(buy, 0, allow_match=False)
    exchange.submit_order(sell, 0, allow_match=False)
    assert buy.status == OrderStatus.OPEN
    assert sell.status == OrderStatus.OPEN
    assert exchange.trade_history == []


def test_engine_step_advances_under_manual_clock():
    clock = ManualClock(datetime(2024, 6, 3, 10, 0, tzinfo=EXCHANGE_TZ))
    company = _company()
    r = RandomTrader("r", 5000, 20, 0)
    r.symbol = "ABC"
    r.activity_rate = 1.0
    engine = LiveEngine(
        Exchange(),
        [r],
        {"ABC": company},
        clock=clock,
        seed=3,
        min_act_sec=0.05,
        max_act_sec=0.05,
    )
    engine.run_for(0.3, step_sec=0.05)
    assert engine.seq > 0
    snap = engine.snapshot("ABC")
    assert snap["phase"] == "continuous"
    assert snap["symbol"] == "ABC"
