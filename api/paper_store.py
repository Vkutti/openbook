"""Paper accounts / orders / fills backed by Supabase Postgres."""

from __future__ import annotations

import time
import uuid
from typing import Any, Optional

from fastapi import HTTPException

from api.db import db_conn, db_enabled, execute, execute_one, execute_on, execute_one_on, log_event

DEFAULT_PAPER_CASH = 100_000.0


def _unique_username(base: str, user_id: str) -> str:
    with db_conn() as conn:
        return _unique_username_on(conn, base, user_id)


def ensure_paper_account(user_id: str, username: str, cash: float = DEFAULT_PAPER_CASH) -> dict:
    """Fast upsert used on every authenticated request — avoid loading full wallet."""
    with db_conn() as conn:
        row = execute_one_on(
            conn,
            "select user_id::text, username from paper_accounts where user_id = %s::uuid",
            (user_id,),
        )
        if row:
            return {"user_id": user_id, "username": row["username"]}
        safe_name = _unique_username_on(conn, username, user_id)
        execute_on(
            conn,
            """
            insert into paper_accounts (user_id, username, cash, reserved_cash)
            values (%s::uuid, %s, %s, 0)
            on conflict (user_id) do nothing
            """,
            (user_id, safe_name, float(cash)),
        )
        # Read back in case of race
        row = execute_one_on(
            conn,
            "select username from paper_accounts where user_id = %s::uuid",
            (user_id,),
        )
        final_name = (row or {}).get("username") or safe_name
    log_event("api", "paper_account_created", user_id=user_id, payload={"username": final_name})
    return {"user_id": user_id, "username": final_name}


def _unique_username_on(conn, base: str, user_id: str) -> str:
    candidate = (base or "trader").strip().lower()[:32] or "trader"
    taken = execute_one_on(
        conn,
        "select user_id::text from paper_accounts where username = %s",
        (candidate,),
    )
    if not taken or taken["user_id"] == user_id:
        return candidate
    suffix = str(user_id).replace("-", "")[:6]
    return f"{candidate[:25]}_{suffix}"


def update_username(user_id: str, username: str) -> dict:
    name = (username or "").strip().lower()
    if not name or len(name) < 2 or len(name) > 32:
        raise HTTPException(status_code=400, detail="invalid username")
    if not all(c.isalnum() or c in "._-" for c in name):
        raise HTTPException(status_code=400, detail="username may use letters, numbers, . _ -")
    clash = execute_one(
        "select user_id::text from paper_accounts where username = %s and user_id <> %s::uuid",
        (name, user_id),
    )
    if clash:
        raise HTTPException(status_code=409, detail="username taken")
    row = execute_one(
        "select user_id::text from paper_accounts where user_id = %s::uuid",
        (user_id,),
    )
    if not row:
        ensure_paper_account(user_id, name)
    else:
        execute(
            """
            update paper_accounts
            set username = %s, updated_at = now()
            where user_id = %s::uuid
            """,
            (name, user_id),
        )
    log_event("api", "paper_username_updated", user_id=user_id, payload={"username": name})
    return account_to_dict(user_id, name)


def _open_orders_from_rows(rows: list[dict]) -> list[dict]:
    return [
        {
            "id": r["id"],
            "symbol": r["symbol"],
            "side": r["side"],
            "type": r.get("type"),
            "quantity": float(r["quantity"]) if r.get("quantity") is not None else None,
            "remaining": float(r["remaining"]) if r.get("remaining") is not None else None,
            "price": float(r["price"]) if r.get("price") is not None else None,
            "client_order_id": r.get("client_order_id"),
            "order_id": r.get("client_order_id") or r["id"],
        }
        for r in rows
    ]


def account_to_dict(user_id: str, username: Optional[str] = None) -> dict:
    with db_conn() as conn:
        acct = execute_one_on(
            conn,
            "select user_id::text, username, cash, reserved_cash, updated_at from paper_accounts where user_id = %s::uuid",
            (user_id,),
        )
        if not acct:
            raise HTTPException(status_code=404, detail="paper account missing")
        positions = execute_on(
            conn,
            "select symbol, quantity from paper_positions where user_id = %s::uuid and quantity > 0",
            (user_id,),
        )
        fills = execute_on(
            conn,
            """
            select order_id, tick, symbol, side, type, quantity, price, created_at
            from paper_fills
            where user_id = %s::uuid
            order by created_at desc, id desc
            limit 200
            """,
            (user_id,),
        )
        open_rows = execute_on(
            conn,
            """
            select id, symbol, side, type, quantity, remaining, price, client_order_id, updated_at
            from paper_open_orders
            where user_id = %s::uuid
            order by updated_at desc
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
        "open_orders": _open_orders_from_rows(open_rows),
        "fills": fill_list,
        "updated_at": time.time(),
    }


def list_open_orders(user_id: str) -> list[dict]:
    rows = execute(
        """
        select id, symbol, side, type, quantity, remaining, price, client_order_id, updated_at
        from paper_open_orders
        where user_id = %s::uuid
        order by updated_at desc
        """,
        (user_id,),
    )
    return _open_orders_from_rows(rows)


def replace_open_orders(user_id: str, orders: list[dict]):
    execute("delete from paper_open_orders where user_id = %s::uuid", (user_id,))
    for o in orders:
        oid = str(o.get("id") or o.get("order_id") or uuid.uuid4())
        execute(
            """
            insert into paper_open_orders (
              id, user_id, symbol, side, type, quantity, remaining, price, client_order_id, updated_at
            ) values (%s, %s::uuid, %s, %s, %s, %s, %s, %s, %s, now())
            """,
            (
                oid,
                user_id,
                str(o.get("symbol") or "").upper(),
                str(o.get("side") or "").upper(),
                o.get("type"),
                float(o.get("quantity") or o.get("remaining") or 0),
                float(o.get("remaining") or o.get("quantity") or 0),
                float(o["price"]) if o.get("price") is not None else None,
                o.get("client_order_id") or o.get("order_id"),
            ),
        )


def list_recent_inbound(user_id: str, limit: int = 40) -> list[dict]:
    rows = execute(
        """
        select id::text, action, symbol, side, type, quantity, price, client_order_id,
               status, error, enqueued_at, processed_at
        from inbound_orders
        where user_id = %s::uuid
        order by enqueued_at desc
        limit %s
        """,
        (user_id, limit),
    )
    return [
        {
            "id": r["id"],
            "order_id": r.get("client_order_id") or r["id"],
            "action": r.get("action"),
            "symbol": r.get("symbol"),
            "side": r.get("side"),
            "type": r.get("type"),
            "quantity": float(r["quantity"]) if r.get("quantity") is not None else None,
            "price": float(r["price"]) if r.get("price") is not None else None,
            "status": r.get("status"),
            "error": r.get("error"),
            "enqueued_at": r.get("enqueued_at").isoformat() if r.get("enqueued_at") else None,
            "processed_at": r.get("processed_at").isoformat() if r.get("processed_at") else None,
        }
        for r in rows
    ]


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
            order.get("client_order_id") or order.get("order_id"),
        ),
    )
    log_event(
        "api",
        "order_enqueued",
        user_id=order["user_id"],
        payload={"order_id": order_id, "action": order.get("action"), "symbol": order.get("symbol")},
    )
    return (row or {}).get("id") or order_id


def reclaim_stale_processing(max_age_seconds: int = 120) -> int:
    """Return inbound rows stuck in processing back to pending."""
    row = execute_one(
        """
        with updated as (
          update inbound_orders
          set status = 'pending', error = null, processed_at = null
          where status = 'processing'
            and enqueued_at < now() - (%s || ' seconds')::interval
          returning id
        )
        select count(*)::int as n from updated
        """,
        (int(max_age_seconds),),
    )
    return int((row or {}).get("n") or 0)


def cancel_pending_submits(user_id: str, *, symbol: str, client_order_id: Optional[str] = None) -> int:
    """Mark matching pending/processing submit rows superseded so they never apply."""
    if client_order_id:
        row = execute_one(
            """
            with updated as (
              update inbound_orders
              set status = 'failed',
                  error = 'superseded_by_cancel',
                  processed_at = now()
              where user_id = %s::uuid
                and action = 'submit'
                and status in ('pending', 'processing')
                and upper(coalesce(symbol, '')) = upper(%s)
                and (
                  id::text = %s
                  or coalesce(client_order_id, '') = %s
                )
              returning id
            )
            select count(*)::int as n from updated
            """,
            (user_id, symbol, client_order_id, client_order_id),
        )
    else:
        row = execute_one(
            """
            with updated as (
              update inbound_orders
              set status = 'failed',
                  error = 'superseded_by_cancel',
                  processed_at = now()
              where user_id = %s::uuid
                and action = 'submit'
                and status in ('pending', 'processing')
                and upper(coalesce(symbol, '')) = upper(%s)
              returning id
            )
            select count(*)::int as n from updated
            """,
            (user_id, symbol),
        )
    return int((row or {}).get("n") or 0)


def claim_pending_orders(max_orders: int = 32) -> list[dict]:
    """Atomically claim pending inbound orders for the worker."""
    reclaim_stale_processing()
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
                "client_order_id": r.get("client_order_id"),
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
