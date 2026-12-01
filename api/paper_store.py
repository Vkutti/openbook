"""Paper accounts / orders / fills backed by Supabase Postgres."""

from __future__ import annotations

import time
import uuid
from typing import Any, Optional

from fastapi import HTTPException

from api.db import db_enabled, execute, execute_one, log_event

DEFAULT_PAPER_CASH = 100_000.0


def ensure_paper_account(user_id: str, username: str, cash: float = DEFAULT_PAPER_CASH) -> dict:
    row = execute_one(
        "select user_id::text, username, cash, reserved_cash from paper_accounts where user_id = %s::uuid",
        (user_id,),
    )
    if row:
        return account_to_dict(user_id, row["username"])
    execute(
        """
        insert into paper_accounts (user_id, username, cash, reserved_cash)
        values (%s::uuid, %s, %s, 0)
        on conflict (user_id) do nothing
        """,
        (user_id, username, float(cash)),
    )
    log_event("api", "paper_account_created", user_id=user_id, payload={"username": username})
    return account_to_dict(user_id, username)


def account_to_dict(user_id: str, username: Optional[str] = None) -> dict:
    acct = execute_one(
        "select user_id::text, username, cash, reserved_cash, updated_at from paper_accounts where user_id = %s::uuid",
        (user_id,),
    )
    if not acct:
        raise HTTPException(status_code=404, detail="paper account missing")
    positions = execute(
        "select symbol, quantity from paper_positions where user_id = %s::uuid and quantity > 0",
        (user_id,),
    )
    fills = execute(
        """
        select order_id, tick, symbol, side, type, quantity, price, created_at
        from paper_fills
        where user_id = %s::uuid
        order by created_at desc, id desc
        limit 200
        """,
        (user_id,),
    )
    shares = {r["symbol"]: float(r["quantity"]) for r in positions}
    fill_list = [
        {
            "order_id": f.get("order_id"),
            "tick": f.get("tick"),
            "symbol": f.get("symbol"),
            "side": f.get("side"),
            "type": f.get("type"),
            "quantity": float(f["quantity"]) if f.get("quantity") is not None else None,
            "price": float(f["price"]) if f.get("price") is not None else None,
        }
        for f in reversed(fills)
    ]
    return {
        "user_id": acct["user_id"],
        "username": username or acct["username"],
        "cash": float(acct["cash"]),
        "reserved_cash": float(acct["reserved_cash"] or 0),
        "shares": shares,
        "open_orders": [],
        "fills": fill_list,
        "updated_at": time.time(),
    }


def load_paper_account(user_id: str) -> dict:
    return account_to_dict(user_id)


def save_paper_account(account: dict):
    user_id = account["user_id"]
    execute(
        """
        update paper_accounts
        set cash = %s, reserved_cash = %s, username = coalesce(%s, username), updated_at = now()
        where user_id = %s::uuid
        """,
        (
            float(account.get("cash") or 0),
            float(account.get("reserved_cash") or 0),
            account.get("username"),
            user_id,
        ),
    )
    # Replace positions
    execute("delete from paper_positions where user_id = %s::uuid", (user_id,))
    for sym, qty in (account.get("shares") or {}).items():
        q = float(qty or 0)
        if q <= 0:
            continue
        execute(
            """
            insert into paper_positions (user_id, symbol, quantity)
            values (%s::uuid, %s, %s)
            """,
            (user_id, str(sym).upper(), q),
        )


def append_fill(user_id: str, fill: dict):
    execute(
        """
        insert into paper_fills (user_id, order_id, tick, symbol, side, type, quantity, price)
        values (%s::uuid, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            user_id,
            fill.get("order_id"),
            fill.get("tick"),
            fill.get("symbol"),
            fill.get("side"),
            fill.get("type"),
            fill.get("quantity"),
            fill.get("price"),
        ),
    )


def enqueue_inbound(order: dict) -> str:
    order_id = order.get("order_id") or str(uuid.uuid4())
    row = execute_one(
        """
        insert into inbound_orders (
          id, user_id, username, action, symbol, side, type, quantity, price,
          client_order_id, status
        ) values (
          %s::uuid, %s::uuid, %s, %s, %s, %s, %s, %s, %s, %s, 'pending'
        )
        returning id::text
        """,
        (
            order_id,
            order["user_id"],
            order.get("username"),
            order.get("action") or "submit",
            order.get("symbol"),
            order.get("side"),
            order.get("type"),
            order.get("quantity"),
            order.get("price"),
            order.get("order_id"),
        ),
    )
    log_event(
        "api",
        "order_enqueued",
        user_id=order["user_id"],
        payload={"order_id": order_id, "action": order.get("action"), "symbol": order.get("symbol")},
    )
    return (row or {}).get("id") or order_id


def claim_pending_orders(max_orders: int = 32) -> list[dict]:
    """Atomically claim pending inbound orders for the worker."""
    rows = execute(
        """
        with cte as (
          select id
          from inbound_orders
          where status = 'pending'
          order by enqueued_at
          for update skip locked
          limit %s
        )
        update inbound_orders o
        set status = 'processing'
        from cte
        where o.id = cte.id
        returning
          o.id::text as order_id,
          o.user_id::text as user_id,
          o.username,
          o.action,
          o.symbol,
          o.side,
          o.type,
          o.quantity,
          o.price,
          o.client_order_id
        """,
        (max_orders,),
    )
    out = []
    for r in rows:
        out.append(
            {
                "order_id": r.get("client_order_id") or r["order_id"],
                "inbound_id": r["order_id"],
                "user_id": r["user_id"],
                "username": r.get("username"),
                "action": r.get("action") or "submit",
                "symbol": r.get("symbol"),
                "side": r.get("side"),
                "type": r.get("type"),
                "quantity": float(r["quantity"]) if r.get("quantity") is not None else None,
                "price": float(r["price"]) if r.get("price") is not None else None,
            }
        )
    return out


def mark_inbound(inbound_id: str, *, ok: bool, error: Optional[str] = None):
    execute(
        """
        update inbound_orders
        set status = %s, error = %s, processed_at = now()
        where id = %s::uuid
        """,
        ("done" if ok else "failed", error, inbound_id),
    )


def using_postgres() -> bool:
    return db_enabled()
