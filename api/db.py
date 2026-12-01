"""Supabase Postgres access for API + worker (service role / connection string)."""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from typing import Any, Iterator, Optional

_pool = None


def database_url() -> Optional[str]:
    return (
        os.environ.get("DATABASE_URL")
        or os.environ.get("SUPABASE_DB_URL")
        or os.environ.get("ASE_DATABASE_URL")
    )


def db_enabled() -> bool:
    return bool(database_url())


def _connect():
    import psycopg
    from psycopg.rows import dict_row

    url = database_url()
    if not url:
        raise RuntimeError("DATABASE_URL / SUPABASE_DB_URL is not set")
    return psycopg.connect(url, row_factory=dict_row)


@contextmanager
def db_conn() -> Iterator[Any]:
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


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
