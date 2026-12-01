"""Auth: Supabase JWT (primary) with legacy HMAC file sessions as fallback."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path
from typing import Optional

from fastapi import Cookie, Header, HTTPException, Request, Response

from api.settings import runs_dir

SESSION_COOKIE = "ase_session"
SESSION_TTL_SEC = 60 * 60 * 24 * 14  # 14 days
DEFAULT_PAPER_CASH = 100_000.0
MAX_ORDER_QTY = 5_000
MAX_ORDER_NOTIONAL = 250_000.0


def _secret() -> bytes:
    raw = os.environ.get("ASE_AUTH_SECRET", "dev-openbook-secret-change-me")
    return raw.encode("utf-8")


def supabase_jwt_secret() -> Optional[str]:
    return os.environ.get("SUPABASE_JWT_SECRET") or os.environ.get("ASE_SUPABASE_JWT_SECRET")


def auth_mode() -> str:
    """supabase | file — supabase when JWT secret + DATABASE_URL present."""
    forced = (os.environ.get("ASE_AUTH_BACKEND") or "").strip().lower()
    if forced in ("supabase", "file"):
        return forced
    from api.db import db_enabled

    if supabase_jwt_secret() and db_enabled():
        return "supabase"
    return "file"


def accounts_root() -> Path:
    root = runs_dir() / "accounts"
    root.mkdir(parents=True, exist_ok=True)
    return root


def users_path() -> Path:
    return accounts_root() / "users.json"


def _load_users() -> dict:
    path = users_path()
    if not path.is_file():
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _save_users(users: dict):
    path = users_path()
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(users, f, indent=2)
    tmp.replace(path)


def _hash_password(password: str, salt: str) -> str:
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
    )
    return digest.hex()


def register_or_login(username: str, password: str) -> dict:
    """Legacy file auth — only when ASE_AUTH_BACKEND=file."""
    if auth_mode() == "supabase":
        raise HTTPException(
            status_code=400,
            detail="use Supabase Auth on the client; POST /auth/login is disabled",
        )
    username = (username or "").strip().lower()
    if not username or len(username) < 2 or len(username) > 32:
        raise HTTPException(status_code=400, detail="invalid username")
    if not password or len(password) < 4:
        raise HTTPException(status_code=400, detail="password too short")
    users = _load_users()
    row = users.get(username)
    if row is None:
        salt = secrets.token_hex(8)
        users[username] = {
            "username": username,
            "salt": salt,
            "password_hash": _hash_password(password, salt),
            "user_id": f"user:{username}",
            "created_at": time.time(),
            "paper_cash": DEFAULT_PAPER_CASH,
        }
        _save_users(users)
        row = users[username]
        _ensure_paper_account_file(row["user_id"], username, float(row["paper_cash"]))
    else:
        expected = row["password_hash"]
        got = _hash_password(password, row["salt"])
        if not hmac.compare_digest(expected, got):
            raise HTTPException(status_code=401, detail="invalid credentials")
        _ensure_paper_account_file(
            row["user_id"], username, float(row.get("paper_cash") or DEFAULT_PAPER_CASH)
        )
    return {"username": username, "user_id": row["user_id"]}


def _sign(payload: str) -> str:
    sig = hmac.new(_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def _verify_legacy(token: str) -> Optional[dict]:
    if not token or "." not in token:
        return None
    payload, sig = token.rsplit(".", 1)
    expect = hmac.new(_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expect, sig):
        return None
    try:
        user_id, username, exp_s = payload.split("|", 2)
        exp = int(exp_s)
    except ValueError:
        return None
    if exp < int(time.time()):
        return None
    return {"user_id": user_id, "username": username, "exp": exp}


def _verify_supabase_jwt(token: str) -> Optional[dict]:
    secret = supabase_jwt_secret()
    if not secret or not token:
        return None
    try:
        import jwt
    except ImportError as exc:
        raise HTTPException(status_code=500, detail="PyJWT not installed") from exc
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            audience="authenticated",
        )
    except jwt.PyJWTError:
        return None
    user_id = payload.get("sub")
    if not user_id:
        return None
    meta = payload.get("user_metadata") or {}
    email = payload.get("email") or ""
    username = (
        meta.get("username")
        or meta.get("preferred_username")
        or (email.split("@")[0] if email else None)
        or str(user_id)[:8]
    )
    return {
        "user_id": str(user_id),
        "username": str(username).lower()[:32],
        "email": email,
        "exp": payload.get("exp"),
        "auth": "supabase",
    }


def mint_session(user_id: str, username: str) -> str:
    exp = int(time.time()) + SESSION_TTL_SEC
    return _sign(f"{user_id}|{username}|{exp}")


def set_session_cookie(response: Response, token: str):
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=SESSION_TTL_SEC,
        path="/",
    )


def clear_session_cookie(response: Response):
    response.delete_cookie(SESSION_COOKIE, path="/")


def current_user(
    request: Request,
    ase_session: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE),
    authorization: Optional[str] = Header(default=None),
) -> dict:
    bearer = None
    if authorization and authorization.lower().startswith("bearer "):
        bearer = authorization.split(" ", 1)[1].strip()

    user = None
    if auth_mode() == "supabase":
        user = _verify_supabase_jwt(bearer or "")
        if user is None and bearer:
            user = _verify_legacy(bearer)
    else:
        token = ase_session or bearer
        user = _verify_legacy(token or "")
        if user is None and bearer:
            user = _verify_supabase_jwt(bearer)

    if user is None:
        raise HTTPException(status_code=401, detail="not authenticated")

    if auth_mode() == "supabase" or user.get("auth") == "supabase":
        try:
            from api.paper_store import ensure_paper_account, using_postgres

            if using_postgres():
                ensure_paper_account(user["user_id"], user["username"])
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"paper store unavailable: {exc}") from exc
    return user


def optional_user(
    request: Request,
    ase_session: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE),
    authorization: Optional[str] = Header(default=None),
) -> Optional[dict]:
    try:
        return current_user(request, ase_session, authorization)
    except HTTPException:
        return None


def paper_account_path(user_id: str) -> Path:
    safe = user_id.replace(":", "_")
    return accounts_root() / f"{safe}.json"


def _ensure_paper_account_file(user_id: str, username: str, cash: float):
    path = paper_account_path(user_id)
    if path.is_file():
        return
    data = {
        "user_id": user_id,
        "username": username,
        "cash": float(cash),
        "shares": {},
        "reserved_cash": 0.0,
        "open_orders": [],
        "fills": [],
        "updated_at": time.time(),
    }
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    tmp.replace(path)


def load_paper_account(user_id: str) -> dict:
    from api.paper_store import load_paper_account as pg_load
    from api.paper_store import using_postgres

    if using_postgres() and (auth_mode() == "supabase" or ("-" in user_id and not user_id.startswith("user:"))):
        return pg_load(user_id)

    path = paper_account_path(user_id)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="paper account missing")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_paper_account(account: dict):
    from api.paper_store import save_paper_account as pg_save
    from api.paper_store import using_postgres

    if using_postgres() and not str(account.get("user_id", "")).startswith("user:"):
        pg_save(account)
        return
    path = paper_account_path(account["user_id"])
    account["updated_at"] = time.time()
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(account, f, indent=2)
    tmp.replace(path)


def inbound_orders_path() -> Path:
    return accounts_root() / "inbound_orders.jsonl"


def enqueue_inbound(order: dict):
    from api.paper_store import enqueue_inbound as pg_enqueue
    from api.paper_store import using_postgres

    if using_postgres() and not str(order.get("user_id", "")).startswith("user:"):
        pg_enqueue(order)
        return
    path = inbound_orders_path()
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(order, separators=(",", ":")) + "\n")
