"""Paper bridge: reject detection, cancel scope, multi-symbol sync."""

from __future__ import annotations

from company.economy import Economy
from exchange.enums import OrderType, Side
from exchange.exchange import Exchange
from main import build_companies, build_traders, seed_everything
from simulation.paper_bridge import (
    _apply_order,
    _parse_exchange_order_id,
    ensure_paper_trader,
    sync_all_paper_traders,
)
from simulation.simulation import Simulation
from traders.action import Action


def _sim(_tmp_path):
    seed_everything(7)
    companies = build_companies()
    symbols = list(companies.keys())[:4]
    companies = {s: companies[s] for s in symbols}
    traders = build_traders(symbols)[:8]
    sim = Simulation(
        Exchange(),
        traders,
        companies=companies,
        days=1,
        economy=Economy(0.05),
        live_mode=True,
        seed=7,
    )
    sim.start()
    # Continuous session so limits can rest
    sim.current_tick = 30
    return sim


def test_parse_exchange_order_id():
    assert _parse_exchange_order_id("user:ABC:42") == "42"
    assert _parse_exchange_order_id("99") == "99"
    assert _parse_exchange_order_id(None) is None


def test_rejected_submit_returns_false(tmp_path):
    sim = _sim(tmp_path)
    account = {
        "user_id": "user:reject",
        "username": "reject",
        "cash": 100.0,
        "shares": {},
        "fills": [],
        "open_orders": [],
        "reserved_cash": 0.0,
    }
    from simulation import paper_bridge as pb

    pb.save_account(account, runs_dir=tmp_path)

    # Absurdly high limit buy with too little cash → rejected by submit_action
    ok, err = _apply_order(
        sim,
        {
            "user_id": "user:reject",
            "symbol": sim.primary_symbol,
            "side": "BUY",
            "type": "LIMIT",
            "quantity": 1000,
            "price": 9999.0,
            "action": "submit",
            "order_id": "ord-reject-1",
        },
        runs_dir=tmp_path,
    )
    assert ok is False
    assert err


def test_cancel_invalid_symbol_does_not_wipe_all(tmp_path):
    sim = _sim(tmp_path)
    account = {
        "user_id": "user:canc",
        "username": "canc",
        "cash": 100_000.0,
        "shares": {},
        "fills": [],
        "open_orders": [],
        "reserved_cash": 0.0,
    }
    from simulation import paper_bridge as pb

    pb.save_account(account, runs_dir=tmp_path)
    trader = ensure_paper_trader(sim, account)
    symbol = sim.primary_symbol
    trader.symbol = symbol
    trader.shares = 0
    trader.money = 100_000.0
    # Rest a cheap far-away bid so it stays open
    sim.submit_action(
        trader,
        Action(Side.BUY, 0.01, 1, OrderType.LIMIT),
        sim.current_tick,
    )
    assert sim.exchange.cancel_trader_orders  # sanity
    resting_before = sum(
        1
        for book in sim.exchange.books.values()
        for side in book.order_book.values()
        for orders in side.values()
        for o in orders
        if o.trader_id == "user:canc"
    )
    assert resting_before >= 1

    ok, err = _apply_order(
        sim,
        {
            "user_id": "user:canc",
            "symbol": "NOTALISTED",
            "action": "cancel",
            "client_order_id": "x",
            "order_id": "cancel-1",
        },
        runs_dir=tmp_path,
    )
    assert ok is False
    assert err == "invalid_symbol"
    resting_after = sum(
        1
        for book in sim.exchange.books.values()
        for side in book.order_book.values()
        for orders in side.values()
        for o in orders
        if o.trader_id == "user:canc"
    )
    assert resting_after == resting_before


def test_cancel_by_exchange_id(tmp_path):
    sim = _sim(tmp_path)
    account = {
        "user_id": "user:cid",
        "username": "cid",
        "cash": 100_000.0,
        "shares": {},
        "fills": [],
        "open_orders": [],
        "reserved_cash": 0.0,
    }
    from simulation import paper_bridge as pb

    pb.save_account(account, runs_dir=tmp_path)
    trader = ensure_paper_trader(sim, account)
    symbol = sim.primary_symbol
    trader.symbol = symbol
    trader.money = 100_000.0
    sim.submit_action(trader, Action(Side.BUY, 0.01, 1, OrderType.LIMIT), sim.current_tick)
    sim.submit_action(trader, Action(Side.BUY, 0.02, 1, OrderType.LIMIT), sim.current_tick)

    book = sim.exchange.get_book(symbol)
    ids = []
    for orders in book.order_book[Side.BUY].values():
        for o in orders:
            if o.trader_id == "user:cid":
                ids.append(o.id)
    assert len(ids) >= 2
    target = ids[0]

    ok, err = _apply_order(
        sim,
        {
            "user_id": "user:cid",
            "symbol": symbol,
            "action": "cancel",
            "client_order_id": f"user:cid:{symbol}:{target}",
            "order_id": "cancel-targeted",
        },
        runs_dir=tmp_path,
    )
    assert ok is True
    assert err is None
    remaining = []
    for orders in book.order_book[Side.BUY].values():
        for o in orders:
            if o.trader_id == "user:cid":
                remaining.append(o.id)
    assert target not in remaining
    assert len(remaining) >= 1


def test_multi_symbol_shares_sync(tmp_path):
    sim = _sim(tmp_path)
    symbols = list(sim.companies.keys())[:2]
    assert len(symbols) == 2
    a, b = symbols
    account = {
        "user_id": "user:multi",
        "username": "multi",
        "cash": 50_000.0,
        "shares": {a: 10, b: 5},
        "fills": [],
        "open_orders": [],
        "reserved_cash": 0.0,
    }
    from simulation import paper_bridge as pb

    pb.save_account(account, runs_dir=tmp_path)
    trader = ensure_paper_trader(sim, account)
    assert trader.shares_by_symbol[a] == 10
    assert trader.shares_by_symbol[b] == 5

    # Place sell on A only — should not wipe B
    ok, err = _apply_order(
        sim,
        {
            "user_id": "user:multi",
            "symbol": a,
            "side": "SELL",
            "type": "LIMIT",
            "quantity": 2,
            "price": 99999.0,  # far ask, rests
            "action": "submit",
            "order_id": "sell-a",
        },
        runs_dir=tmp_path,
    )
    assert ok is True, err
    loaded = pb.load_account("user:multi", runs_dir=tmp_path)
    assert int(loaded["shares"].get(b) or 0) == 5
    assert int(loaded["shares"].get(a) or 0) == 8  # 10 - 2 reserved/resting


def test_sync_all_paper_traders_persists(tmp_path):
    sim = _sim(tmp_path)
    account = {
        "user_id": "user:sync",
        "username": "sync",
        "cash": 12_345.0,
        "shares": {},
        "fills": [],
        "open_orders": [],
        "reserved_cash": 0.0,
    }
    from simulation import paper_bridge as pb

    pb.save_account(account, runs_dir=tmp_path)
    trader = ensure_paper_trader(sim, account)
    trader.money = 11_000.0
    trader.mark_paper_dirty()
    n = sync_all_paper_traders(sim, runs_dir=tmp_path)
    assert n >= 1
    loaded = pb.load_account("user:sync", runs_dir=tmp_path)
    assert abs(float(loaded["cash"]) - 11_000.0) < 0.01
    # Clean wallets are skipped unless force=True
    trader.money = 10_500.0
    skipped = sync_all_paper_traders(sim, runs_dir=tmp_path, force=False)
    assert skipped == 0
    forced = sync_all_paper_traders(sim, runs_dir=tmp_path, force=True)
    assert forced >= 1
    loaded = pb.load_account("user:sync", runs_dir=tmp_path)
    assert abs(float(loaded["cash"]) - 10_500.0) < 0.01
