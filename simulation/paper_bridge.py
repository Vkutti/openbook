"""Worker-side paper order drain: Postgres queue (or JSONL fallback) → CLOB."""

from __future__ import annotations

import fcntl
import json
import time
from pathlib import Path
from typing import Optional, Tuple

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
    shares_map = {str(k).upper(): int(v) for k, v in (account.get("shares") or {}).items() if int(v or 0) > 0}
    existing = simulation.trader_map.get(user_id)
    if isinstance(existing, PaperTrader):
        existing.money = float(account.get("cash") or 0)
        existing.shares_by_symbol = dict(shares_map)
        sym = existing.symbol or simulation.primary_symbol
        existing.shares = int(shares_map.get(str(sym).upper()) or 0)
        return existing
    symbol = max(shares_map, key=shares_map.get) if shares_map else simulation.primary_symbol
    trader = PaperTrader(
        user_id=user_id,
        username=account.get("username") or user_id,
        money=float(account.get("cash") or 0),
        shares=int(shares_map.get(str(symbol).upper()) or 0),
        symbol=symbol,
    )
    trader.shares_by_symbol = dict(shares_map)
    simulation.traders.append(trader)
    simulation.trader_map[user_id] = trader
    return trader


def _sync_account_from_trader(account: dict, trader: PaperTrader, symbol: str):
    account["cash"] = float(trader.money)
    shares = dict(getattr(trader, "shares_by_symbol", None) or {})
    shares[str(symbol).upper()] = max(0, int(trader.shares))
    account["shares"] = {k: int(v) for k, v in shares.items() if int(v or 0) > 0}
    trader.shares_by_symbol = dict(account["shares"])


def _compute_reserved_cash(simulation, trader_id: str) -> float:
    total = 0.0
    books = getattr(simulation.exchange, "books", None) or {}
    for book in books.values():
        side_map = getattr(book, "order_book", None) or {}
        for _side, levels in side_map.items():
            for _price, orders in (levels or {}).items():
                for order in orders:
                    if getattr(order, "trader_id", None) != trader_id:
                        continue
                    total += float(getattr(order, "reserved_cash", 0) or 0)
    return total


def _list_resting_orders(simulation, trader_id: str, client_order_id: Optional[str] = None) -> list[dict]:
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
                    oid = str(getattr(order, "id", ""))
                    coid = getattr(order, "client_order_id", None) or client_order_id
                    out.append(
                        {
                            "id": f"{trader_id}:{symbol}:{oid}",
                            "symbol": symbol,
                            "side": side_s,
                            "type": type_s,
                            "quantity": float(getattr(order, "quantity", rem) or rem),
                            "remaining": rem,
                            "price": float(order.price) if getattr(order, "price", None) is not None else None,
                            "client_order_id": coid,
                            "order_id": oid,
                        }
                    )
    return out


def _trader_has_resting(simulation, trader_id: str, symbol: str) -> bool:
    book = simulation.exchange.get_book(symbol)
    side_map = getattr(book, "order_book", None) or {}
    for _side, levels in side_map.items():
        for _price, orders in (levels or {}).items():
            for order in orders:
                if getattr(order, "trader_id", None) == trader_id:
                    if float(getattr(order, "remaining_quantity", 0) or 0) > 0:
                        return True
    return False


def _persist_open_orders(account: dict, simulation, runs_dir=None, client_order_id: Optional[str] = None):
    user_id = account["user_id"]
    resting = _list_resting_orders(simulation, user_id, client_order_id=client_order_id)
    # Preserve prior client_order_id when re-snapshotting if exchange orders lack it.
    prior = {str(o.get("order_id")): o.get("client_order_id") for o in (account.get("open_orders") or [])}
    for o in resting:
        if not o.get("client_order_id") and o.get("order_id") in prior:
            o["client_order_id"] = prior[o["order_id"]]
    account["open_orders"] = resting
    account["reserved_cash"] = round(_compute_reserved_cash(simulation, user_id), 2)
    if _pg_enabled() and not str(user_id).startswith("user:"):
        from api.paper_store import replace_open_orders, save_paper_account

        save_paper_account(account)
        replace_open_orders(user_id, resting)
    else:
        save_account(account, runs_dir=runs_dir)


def persist_paper_trader_state(simulation, trader: PaperTrader, runs_dir=None):
    """Write wallet + open orders after sim-driven refunds/expiry."""
    account = load_account(trader.trader_id, runs_dir=runs_dir)
    if account is None:
        account = {
            "user_id": trader.trader_id,
            "username": getattr(trader, "username", trader.trader_id),
            "cash": float(trader.money),
            "shares": dict(getattr(trader, "shares_by_symbol", None) or {}),
            "reserved_cash": 0.0,
            "fills": [],
            "open_orders": [],
        }
    else:
        account["cash"] = float(trader.money)
        by_sym = dict(getattr(trader, "shares_by_symbol", None) or {})
        if getattr(trader, "symbol", None):
            by_sym[str(trader.symbol).upper()] = max(0, int(trader.shares))
        account["shares"] = {k: int(v) for k, v in by_sym.items() if int(v or 0) > 0}
        trader.shares_by_symbol = dict(account["shares"])
    _persist_open_orders(account, simulation, runs_dir=runs_dir)
    if hasattr(trader, "_paper_dirty"):
        trader._paper_dirty = False


def sync_all_paper_traders(simulation, runs_dir=None, force: bool = False) -> int:
    """Persist PaperTraders. Skips clean wallets unless ``force`` (periodic safety)."""
    n = 0
    for trader in list(getattr(simulation, "traders", []) or []):
        if not isinstance(trader, PaperTrader):
            continue
        if not force and not getattr(trader, "_paper_dirty", True):
            continue
        try:
            persist_paper_trader_state(simulation, trader, runs_dir=runs_dir)
            n += 1
        except Exception:
            if hasattr(trader, "mark_paper_dirty"):
                trader.mark_paper_dirty()
            continue
    return n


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


def _parse_exchange_order_id(client_ref: Optional[str]) -> Optional[str]:
    """Extract exchange order id from `user:SYM:123` or bare id."""
    if not client_ref:
        return None
    text = str(client_ref)
    if ":" in text:
        parts = text.split(":")
        return parts[-1] if parts[-1] else None
    return text


def drain_inbound_orders(simulation, runs_dir=None, max_orders: int = 50) -> int:
    """Process pending paper orders. Returns count applied."""
    if _pg_enabled():
        return _drain_postgres(simulation, max_orders=max_orders, runs_dir=runs_dir)
    return _drain_jsonl(simulation, runs_dir=runs_dir, max_orders=max_orders)


def _drain_postgres(simulation, max_orders: int = 50, runs_dir=None) -> int:
    from api.db import log_event
    from api.paper_store import claim_pending_orders, mark_inbound, reclaim_stale_processing

    reclaim_stale_processing()
    claimed = claim_pending_orders(max_orders=max_orders)
    applied = 0
    for order in claimed:
        inbound_id = order.get("inbound_id") or order.get("order_id")
        try:
            ok, err = _apply_order(simulation, order, runs_dir=runs_dir, persist_fill_pg=True)
            mark_inbound(inbound_id, ok=ok, error=None if ok else (err or "apply_failed"))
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
                    payload={"order_id": order.get("order_id"), "error": err},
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
    lock_path = accounts_dir(runs_dir) / "inbound_orders.lock"
    applied = 0
    with open(lock_path, "a+", encoding="utf-8") as lockf:
        fcntl.flock(lockf.fileno(), fcntl.LOCK_EX)
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
            path.write_text("", encoding="utf-8")
        finally:
            fcntl.flock(lockf.fileno(), fcntl.LOCK_UN)

    leftover = []
    with open(processed_path, "a", encoding="utf-8") as sink:
        for line in lines:
            if not line.strip():
                continue
            if applied >= max_orders:
                leftover.append(line)
                continue
            try:
                order = json.loads(line)
            except json.JSONDecodeError:
                continue
            ok, err = _apply_order(simulation, order, runs_dir=runs_dir)
            sink.write(
                json.dumps({**order, "applied": ok, "error": err, "ts": time.time()}) + "\n"
            )
            if ok:
                applied += 1

    if leftover:
        with open(lock_path, "a+", encoding="utf-8") as lockf:
            fcntl.flock(lockf.fileno(), fcntl.LOCK_EX)
            try:
                with open(path, "a", encoding="utf-8") as q:
                    for line in leftover:
                        q.write(line + "\n")
            finally:
                fcntl.flock(lockf.fileno(), fcntl.LOCK_UN)
    return applied


def _apply_order(
    simulation, order: dict, runs_dir=None, persist_fill_pg: bool = False
) -> Tuple[bool, Optional[str]]:
    user_id = order.get("user_id")
    if not user_id:
        return False, "missing_user"
    account = load_account(user_id, runs_dir=runs_dir)
    if account is None:
        return False, "account_missing"
    trader = ensure_paper_trader(simulation, account)
    symbol = (order.get("symbol") or "").upper()

    if order.get("action") == "cancel":
        if not symbol or symbol not in simulation.companies:
            return False, "invalid_symbol"
        trader.money = float(account.get("cash") or 0)
        shares_map = {str(k).upper(): int(v) for k, v in (account.get("shares") or {}).items()}
        trader.shares_by_symbol = dict(shares_map)
        trader.symbol = symbol
        trader.shares = int(shares_map.get(symbol) or 0)

        target_ref = (
            order.get("client_order_id")
            or order.get("target_order_id")
            or order.get("order_id")
        )
        exchange_id = _parse_exchange_order_id(target_ref)
        cancelled = []
        if exchange_id and hasattr(simulation.exchange, "cancel_order_by_id"):
            cancelled = simulation.exchange.cancel_order_by_id(
                user_id, exchange_id, symbol=symbol
            )
        if not cancelled:
            # Fall back to cancel-all on this symbol only (never all symbols).
            cancelled = simulation.exchange.cancel_trader_orders(user_id, symbol=symbol)
        for order_obj in cancelled:
            if hasattr(simulation, "_refund_order"):
                simulation._refund_order(order_obj)
        account["cash"] = float(trader.money)
        _sync_account_from_trader(account, trader, symbol)
        save_account(account, runs_dir=runs_dir)
        _persist_open_orders(account, simulation, runs_dir=runs_dir)
        if hasattr(trader, "_paper_dirty"):
            trader._paper_dirty = False
        return True, None

    if not symbol or symbol not in simulation.companies:
        return False, "invalid_symbol"
    trader.symbol = symbol
    shares_map = {str(k).upper(): int(v) for k, v in (account.get("shares") or {}).items()}
    trader.shares_by_symbol = dict(shares_map)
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
            return False, "invalid_quantity"
        if otype == OrderType.LIMIT and price is None:
            return False, "limit_requires_price"
        action = Action(side, float(price) if price is not None else None, qty, otype)

        book = simulation.exchange.get_book(symbol)
        hist_len = len(getattr(book, "trade_history", []) or [])
        money_before = float(trader.money)
        shares_before = int(trader.shares)
        simulation.submit_action(trader, action, simulation.current_tick)
        trades = _recent_trades_for_trader(simulation, symbol, user_id, hist_len)
        resting = _trader_has_resting(simulation, user_id, symbol)
        accepted = bool(trades) or resting or (
            float(trader.money) != money_before or int(trader.shares) != shares_before
        )
        if not accepted:
            reason = "rejected"
            if simulation._is_halted(symbol):
                reason = "halted"
            elif otype == OrderType.MARKET:
                reason = "no_liquidity_or_session"
            return False, reason

        client_oid = order.get("order_id") or order.get("client_order_id")
        # Stamp client_order_id onto newly resting orders for this trader/symbol.
        side_map = getattr(book, "order_book", None) or {}
        for _side, levels in side_map.items():
            for _price, orders in (levels or {}).items():
                for o in orders:
                    if getattr(o, "trader_id", None) == user_id and not getattr(
                        o, "client_order_id", None
                    ):
                        o.client_order_id = client_oid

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
                    "order_id": client_oid,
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
        _persist_open_orders(account, simulation, runs_dir=runs_dir, client_order_id=client_oid)
        if hasattr(trader, "_paper_dirty"):
            trader._paper_dirty = False
        return True, None
    except Exception as exc:
        return False, str(exc)[:200]
