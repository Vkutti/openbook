"""Supabase Postgres access for API + worker (service role / connection string)."""

from __future__ import annotations

import json
import logging
import os
import threading
from contextlib import contextmanager
from typing import Any, Iterator, Optional

_pool = None
_pool_lock = threading.Lock()
_log = logging.getLogger("ase-db")


def database_url() -> Optional[str]:
    return (
        os.environ.get("DATABASE_URL")
        or os.environ.get("SUPABASE_DB_URL")
        or os.environ.get("ASE_DATABASE_URL")
    )


def db_enabled() -> bool:
    return bool(database_url())


def _get_pool():
    """Lazy process-wide connection pool — avoids SSL handshake per query."""
    global _pool
    if _pool is not None:
        return _pool
    with _pool_lock:
        if _pool is not None:
            return _pool
        url = database_url()
        if not url:
            raise RuntimeError("DATABASE_URL / SUPABASE_DB_URL is not set")
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        # Prefer Supabase Session pooler (IPv4). Direct db.*.supabase.co is
        # often IPv6-only and will burn connect_timeout on some hosts.
        if "db." in url and ".supabase.co" in url and "pooler.supabase.com" not in url:
            _log.warning(
                "DATABASE_URL looks like a direct Supabase host; prefer the "
                "Session pooler URI from Dashboard → Connect for reliable IPv4"
            )

        # Short checkout timeout: never stall the live poll loop (~1Hz desk) when
        # Postgres is unreachable (e.g. IPv6-only direct host from Railway).
        checkout_timeout = float(os.environ.get("ASE_DB_POOL_TIMEOUT", "2"))
        connect_timeout = int(os.environ.get("ASE_DB_CONNECT_TIMEOUT", "3"))
        _pool = ConnectionPool(
            conninfo=url,
            min_size=1,
            max_size=int(os.environ.get("ASE_DB_POOL_MAX", "8")),
            timeout=max(0.5, checkout_timeout),
            kwargs={
                "row_factory": dict_row,
                "connect_timeout": max(1, connect_timeout),
            },
            open=True,
            # Recycle before Supabase idle closes
            max_lifetime=60 * 25,
            max_idle=60 * 5,
        )
        return _pool


def close_pool():
    """Close the process pool cleanly (avoids ConnectionPool.__del__ join noise)."""
    global _pool
    with _pool_lock:
        pool = _pool
        _pool = None
    if pool is None:
        return
    try:
        pool.close(timeout=2.0)
    except Exception:
        _log.exception("db pool close failed")


@contextmanager
def db_conn() -> Iterator[Any]:
    pool = _get_pool()
    with pool.connection() as conn:
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def execute(sql: str, params: tuple | dict | None = None) -> list[dict]:
    with db_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params or ())
            if cur.description is None:
                return []
            return list(cur.fetchall())


def execute_one(sql: str, params: tuple | dict | None = None) -> Optional[dict]:
    rows = execute(sql, params)
    return rows[0] if rows else None


def execute_on(conn, sql: str, params: tuple | dict | None = None) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(sql, params or ())
        if cur.description is None:
            return []
        return list(cur.fetchall())


def execute_one_on(conn, sql: str, params: tuple | dict | None = None) -> Optional[dict]:
    rows = execute_on(conn, sql, params)
    return rows[0] if rows else None


def log_event(
    source: str,
    event: str,
    *,
    level: str = "info",
    user_id: Optional[str] = None,
    payload: Optional[dict] = None,
):
    if not db_enabled():
        return
    try:
        execute(
            """
            insert into app_logs (level, source, event, user_id, payload)
            values (%s, %s, %s, %s::uuid, %s::jsonb)
            """,
            (
                level,
                source,
                event,
                user_id,
                json.dumps(payload or {}),
            ),
        )
    except Exception:
        # Logging must never break trading path
        pass
