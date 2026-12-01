"""Worker-side paper order drain: Postgres queue (or JSONL fallback) → CLOB."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

from exchange.enums import OrderType, Side
from simulation.recorder import DEFAULT_RUNS_DIR
from traders.action import Action
from traders.paper_trader import PaperTrader


def accounts_dir(runs_dir=None) -> Path:
    root = Path(runs_dir) if runs_dir is not None else DEFAULT_RUNS_DIR
    path = root / "accounts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def inbound_path(runs_dir=None) -> Path:
    return accounts_dir(runs_dir) / "inbound_orders.jsonl"


def account_path(user_id: str, runs_dir=None) -> Path:
    safe = user_id.replace(":", "_")
    return accounts_dir(runs_dir) / f"{safe}.json"


def _pg_enabled() -> bool:
    try:
        from api.db import db_enabled

        return db_enabled()
    except Exception:
        return False


def load_account(user_id: str, runs_dir=None) -> Optional[dict]:
    if _pg_enabled() and "-" in str(user_id) and not str(user_id).startswith("user:"):
        try:
            from api.paper_store import load_paper_account

            return load_paper_account(user_id)
        except Exception:
            return None
    path = account_path(user_id, runs_dir=runs_dir)
    if not path.is_file():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_account(account: dict, runs_dir=None):
    if _pg_enabled() and not str(account.get("user_id", "")).startswith("user:"):
        from api.paper_store import save_paper_account

        save_paper_account(account)
        return
    path = account_path(account["user_id"], runs_dir=runs_dir)
    account["updated_at"] = time.time()
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(account, f, indent=2)
    tmp.replace(path)


def ensure_paper_trader(simulation, account: dict) -> PaperTrader:
    user_id = account["user_id"]
    existing = simulation.trader_map.get(user_id)
    if isinstance(existing, PaperTrader):
        existing.money = float(account.get("cash") or 0)
        total_shares = sum(int(v) for v in (account.get("shares") or {}).values())
        existing.shares = total_shares
        return existing
    shares_map = account.get("shares") or {}
    symbol = max(shares_map, key=shares_map.get) if shares_map else simulation.primary_symbol
    trader = PaperTrader(
        user_id=user_id,
        username=account.get("username") or user_id,
        money=float(account.get("cash") or 0),
        shares=sum(int(v) for v in shares_map.values()),
        symbol=symbol,
    )
    simulation.traders.append(trader)
    simulation.trader_map[user_id] = trader
    return trader


def _sync_account_from_trader(account: dict, trader: PaperTrader, symbol: str):
    account["cash"] = float(trader.money)
    shares = dict(account.get("shares") or {})
    others = sum(int(v) for k, v in shares.items() if k != symbol)
    shares[symbol] = max(0, int(trader.shares) - others)
    account["shares"] = shares


def _list_resting_orders(simulation, trader_id: str) -> list[dict]:
    out = []
    books = getattr(simulation.exchange, "books", None) or {}
    for symbol, book in books.items():
        side_map = getattr(book, "order_book", None) or {}
        for side, levels in side_map.items():
            side_s = side.name if hasattr(side, "name") else str(side)
            for _price, orders in (levels or {}).items():
                for order in orders:
                    if getattr(order, "trader_id", None) != trader_id:
                        continue
                    rem = float(getattr(order, "remaining_quantity", 0) or 0)
                    if rem <= 0:
                        continue
                    otype = getattr(order, "type", None)
                    type_s = otype.name if hasattr(otype, "name") else str(otype or "LIMIT")
                    out.append(
                        {
                            "id": f"{trader_id}:{symbol}:{getattr(order, 'id', id(order))}",
                            "symbol": symbol,
                            "side": side_s,
                            "type": type_s,
                            "quantity": float(getattr(order, "quantity", rem) or rem),
                            "remaining": rem,
                            "price": float(order.price) if getattr(order, "price", None) is not None else None,
                            "client_order_id": None,
                            "order_id": str(getattr(order, "id", "")),
                        }
                    )
    return out


def _persist_open_orders(account: dict, simulation, runs_dir=None):
    user_id = account["user_id"]
    resting = _list_resting_orders(simulation, user_id)
    account["open_orders"] = resting
    if _pg_enabled() and not str(user_id).startswith("user:"):
        from api.paper_store import replace_open_orders

        replace_open_orders(user_id, resting)
    else:
        save_account(account, runs_dir=runs_dir)


def _recent_trades_for_trader(simulation, symbol: str, trader_id: str, after_len: int) -> list:
    book = simulation.exchange.get_book(symbol)
    history = list(getattr(book, "trade_history", []) or [])
    new_trades = history[after_len:]
    matched = []
    for trade in new_trades:
        buy_id = getattr(trade, "buy_trader_id", None)
        sell_id = getattr(trade, "sell_trader_id", None)
        if buy_id == trader_id or sell_id == trader_id:
            matched.append(trade)
    return matched


def drain_inbound_orders(simulation, runs_dir=None, max_orders: int = 50) -> int:
    """Process pending paper orders. Returns count applied."""
    if _pg_enabled():
        return _drain_postgres(simulation, max_orders=max_orders, runs_dir=runs_dir)
    return _drain_jsonl(simulation, runs_dir=runs_dir, max_orders=max_orders)


def _drain_postgres(simulation, max_orders: int = 50, runs_dir=None) -> int:
    from api.db import log_event
    from api.paper_store import append_fill, claim_pending_orders, mark_inbound

    claimed = claim_pending_orders(max_orders=max_orders)
    applied = 0
    for order in claimed:
        inbound_id = order.get("inbound_id") or order.get("order_id")
        try:
            ok = _apply_order(simulation, order, runs_dir=runs_dir, persist_fill_pg=True)
            mark_inbound(inbound_id, ok=ok, error=None if ok else "apply_failed")
            if ok:
                applied += 1
                log_event(
                    "worker",
                    "order_applied",
                    user_id=order.get("user_id"),
                    payload={"order_id": order.get("order_id"), "symbol": order.get("symbol")},
                )
            else:
                log_event(
                    "worker",
                    "order_failed",
                    level="warn",
                    user_id=order.get("user_id"),
                    payload={"order_id": order.get("order_id")},
                )
        except Exception as exc:
            mark_inbound(inbound_id, ok=False, error=str(exc)[:500])
            log_event(
                "worker",
                "order_failed",
                level="error",
                user_id=order.get("user_id"),
                payload={"error": str(exc)[:300]},
            )
    return applied


def _drain_jsonl(simulation, runs_dir=None, max_orders: int = 50) -> int:
    path = inbound_path(runs_dir=runs_dir)
    if not path.is_file() or path.stat().st_size == 0:
        return 0
    processed_path = accounts_dir(runs_dir) / "inbound_processed.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("", encoding="utf-8")
    applied = 0
    with open(processed_path, "a", encoding="utf-8") as sink:
        for line in lines:
            if not line.strip() or applied >= max_orders:
                if line.strip():
                    with open(path, "a", encoding="utf-8") as q:
                        q.write(line + "\n")
                continue
            try:
                order = json.loads(line)
            except json.JSONDecodeError:
                continue
            ok = _apply_order(simulation, order, runs_dir=runs_dir)
            sink.write(json.dumps({**order, "applied": ok, "ts": time.time()}) + "\n")
            if ok:
                applied += 1
    return applied


def _apply_order(simulation, order: dict, runs_dir=None, persist_fill_pg: bool = False) -> bool:
    user_id = order.get("user_id")
    if not user_id:
        return False
    account = load_account(user_id, runs_dir=runs_dir)
    if account is None:
        return False
    trader = ensure_paper_trader(simulation, account)
    symbol = (order.get("symbol") or simulation.primary_symbol or "").upper()
    if order.get("action") == "cancel":
        # Align in-memory wallet with persisted cash before refunding reservations.
        trader.money = float(account.get("cash") or 0)
        if not symbol or symbol not in simulation.companies:
            symbols = list(getattr(simulation.exchange, "books", {}).keys()) or [
                simulation.primary_symbol
            ]
        else:
            symbols = [symbol]
        for sym in symbols:
            if sym not in simulation.companies:
                continue
            cancelled = simulation.exchange.cancel_trader_orders(user_id, symbol=sym)
            for order_obj in cancelled:
                if hasattr(simulation, "_refund_order"):
                    simulation._refund_order(order_obj)
        account["cash"] = float(trader.money)
        account["reserved_cash"] = 0.0
        save_account(account, runs_dir=runs_dir)
        _persist_open_orders(account, simulation, runs_dir=runs_dir)
        return True

    if symbol not in simulation.companies:
        return False
    trader.symbol = symbol
    shares_map = account.get("shares") or {}
    other = sum(int(v) for k, v in shares_map.items() if k != symbol)
    trader.shares = int(shares_map.get(symbol) or 0)
    trader.money = float(account.get("cash") or 0)

    side_s = str(order.get("side") or "").upper()
    type_s = str(order.get("type") or "LIMIT").upper()
    try:
        side = Side.BUY if side_s == "BUY" else Side.SELL
        otype = OrderType.MARKET if type_s == "MARKET" else OrderType.LIMIT
        qty = int(order.get("quantity") or 0)
        price = order.get("price")
        if qty <= 0:
            return False
        if otype == OrderType.LIMIT and price is None:
            return False
        action = Action(side, float(price) if price is not None else None, qty, otype)

        book = simulation.exchange.get_book(symbol)
        hist_len = len(getattr(book, "trade_history", []) or [])
        simulation.submit_action(trader, action, simulation.current_tick)
        # trader.shares after submit is symbol-local (reservations); restore multi-symbol total for sync
        trades = _recent_trades_for_trader(simulation, symbol, user_id, hist_len)
        trader.shares = int(trader.shares) + other
        _sync_account_from_trader(account, trader, symbol)

        fills = []
        for trade in trades:
            t_price = float(getattr(trade, "price", None) or price or 0)
            t_qty = float(getattr(trade, "quantity", None) or 0)
            if t_qty <= 0:
                continue
            buy_id = getattr(trade, "buy_trader_id", None)
            fill_side = "BUY" if buy_id == user_id else "SELL"
            fills.append(
                {
                    "tick": simulation.current_tick,
                    "symbol": symbol,
                    "side": fill_side,
                    "type": type_s,
                    "quantity": t_qty,
                    "price": t_price,
                    "order_id": order.get("order_id"),
                }
            )

        if fills:
            account.setdefault("fills", [])
            for fill in fills:
                if persist_fill_pg and _pg_enabled():
                    from api.paper_store import append_fill

                    append_fill(user_id, fill)
                account["fills"].append(fill)
            account["fills"] = account["fills"][-200:]

        save_account(account, runs_dir=runs_dir)
        _persist_open_orders(account, simulation, runs_dir=runs_dir)
        return True
    except Exception:
        return False
