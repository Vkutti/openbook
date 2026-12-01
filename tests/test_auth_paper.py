"""Phase 4: auth + paper order enqueue."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from api.app import app
from api.auth import accounts_root, inbound_orders_path


client = TestClient(app)


def test_login_register_and_me(tmp_path, monkeypatch):
    monkeypatch.setenv("ASE_RUNS_DIR", str(tmp_path))
    # recreate client after env? auth uses runs_dir() at call time — ok
    from api import auth as auth_mod
    import api.app as app_mod

    monkeypatch.setattr(auth_mod, "runs_dir", lambda: Path(tmp_path))
    monkeypatch.setattr(app_mod, "RUNS_DIR", Path(tmp_path))

    res = client.post("/auth/login", json={"username": "alice", "password": "secret"})
    assert res.status_code == 200
    assert res.json()["user"]["username"] == "alice"
    assert "ase_session" in res.cookies

    me = client.get("/me")
    assert me.status_code == 200
    assert me.json()["user"]["username"] == "alice"

    pf = client.get("/me/portfolio")
    assert pf.status_code == 200
    assert pf.json()["equity"]["cash"] == 100000.0


def test_place_order_enqueues(tmp_path, monkeypatch):
    from api import auth as auth_mod
    import api.app as app_mod

    monkeypatch.setattr(auth_mod, "runs_dir", lambda: Path(tmp_path))
    monkeypatch.setattr(app_mod, "RUNS_DIR", Path(tmp_path))
    (Path(tmp_path) / "accounts").mkdir(parents=True, exist_ok=True)

    client.post("/auth/login", json={"username": "bob", "password": "secret"})
    res = client.post(
        "/orders",
        json={"symbol": "ABC", "side": "BUY", "type": "LIMIT", "quantity": 5, "price": 10.0},
    )
    assert res.status_code == 200
    path = Path(tmp_path) / "accounts" / "inbound_orders.jsonl"
    assert path.is_file()
    line = path.read_text(encoding="utf-8").strip().splitlines()[-1]
    order = json.loads(line)
    assert order["symbol"] == "ABC"
    assert order["side"] == "BUY"
    assert order["user_id"].startswith("user:")


def test_unauthenticated_me_401():
    # fresh client without cookies
    bare = TestClient(app)
    res = bare.get("/me")
    assert res.status_code == 401
