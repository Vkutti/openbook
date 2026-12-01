"""Worker-side paper order drain: inbound JSONL → CLOB via Simulation.submit_action."""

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


def load_account(user_id: str, runs_dir=None) -> Optional[dict]:
    path = account_path(user_id, runs_dir=runs_dir)
    if not path.is_file():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_account(account: dict, runs_dir=None):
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
        # shares held as total; symbol-specific inventory tracked on account
        total_shares = sum(int(v) for v in (account.get("shares") or {}).values())
        existing.shares = total_shares
        return existing
    # Primary symbol = largest position or first listed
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
    """Reflect cash; keep per-symbol shares map best-effort."""
    account["cash"] = float(trader.money)
    shares = dict(account.get("shares") or {})
    # After a fill on `symbol`, trader.shares is total — approximate by writing symbol slot
    # For multi-symbol paper, we update the active symbol to trader.shares - others
    others = sum(int(v) for k, v in shares.items() if k != symbol)
    shares[symbol] = max(0, int(trader.shares) - others)
    account["shares"] = shares


def drain_inbound_orders(simulation, runs_dir=None, max_orders: int = 50) -> int:
    """Process pending paper orders. Returns count applied."""
    path = inbound_path(runs_dir=runs_dir)
    if not path.is_file() or path.stat().st_size == 0:
        return 0
    processed_path = accounts_dir(runs_dir) / "inbound_processed.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("", encoding="utf-8")  # clear queue
    applied = 0
    with open(processed_path, "a", encoding="utf-8") as sink:
        for line in lines:
            if not line.strip() or applied >= max_orders:
                if line.strip():
                    # re-queue overflow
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


def _apply_order(simulation, order: dict, runs_dir=None) -> bool:
    user_id = order.get("user_id")
    if not user_id:
        return False
    account = load_account(user_id, runs_dir=runs_dir)
    if account is None:
        return False
    trader = ensure_paper_trader(simulation, account)
    symbol = (order.get("symbol") or simulation.primary_symbol).upper()
    if symbol not in simulation.companies:
        return False
    trader.symbol = symbol
    # Align trader shares for this symbol before submit
    shares_map = account.get("shares") or {}
    # Temporarily set shares to this symbol's inventory for collateral checks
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
        if order.get("action") == "cancel":
            cancelled = simulation.exchange.cancel_trader_orders(user_id, symbol=symbol)
            for order_obj in cancelled:
                if hasattr(simulation, "_refund_order"):
                    simulation._refund_order(order_obj)
            account["cash"] = float(trader.money)
            save_account(account, runs_dir=runs_dir)
            return True
        simulation.submit_action(trader, action, simulation.current_tick)
        # After submit/match, money/shares updated on trader — persist
        # Restore total shares = this symbol + others
        trader.shares = int(trader.shares) + other
        _sync_account_from_trader(account, trader, symbol)
        # Record fill hint if tape advanced
        account.setdefault("fills", [])
        account["fills"].append(
            {
                "tick": simulation.current_tick,
                "symbol": symbol,
                "side": side_s,
                "type": type_s,
                "quantity": qty,
                "price": price,
                "order_id": order.get("order_id"),
            }
        )
        account["fills"] = account["fills"][-200:]
        save_account(account, runs_dir=runs_dir)
        return True
    except Exception:
        return False
