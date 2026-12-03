"""Phase 8: CORS / WS caps / production settings."""

import pytest
from fastapi.testclient import TestClient

from api import settings
from api.app import _acquire_ws, _release_ws, _ws_lock, app


@pytest.fixture(autouse=True)
def _reset_ws_clients():
    with _ws_lock:
        # Ensure a clean counter between tests
        import api.app as app_mod

        app_mod._ws_clients = 0
    yield
    with _ws_lock:
        app_mod._ws_clients = 0


def test_cors_origins_dev_defaults(monkeypatch):
    monkeypatch.delenv("ASE_CORS_ORIGINS", raising=False)
    monkeypatch.delenv("ASE_PRODUCTION", raising=False)
    origins = settings.cors_origins()
    assert "http://127.0.0.1:5173" in origins
    assert "http://localhost:5173" in origins


def test_cors_origins_production_fail_closed(monkeypatch):
    monkeypatch.delenv("ASE_CORS_ORIGINS", raising=False)
    monkeypatch.setenv("ASE_PRODUCTION", "1")
    assert settings.cors_origins() == []


def test_cors_origins_explicit_list(monkeypatch):
    monkeypatch.setenv(
        "ASE_CORS_ORIGINS",
        "https://desk.example.com, https://preview.example.com ",
    )
    assert settings.cors_origins() == [
        "https://desk.example.com",
        "https://preview.example.com",
    ]


def test_cors_origin_regex(monkeypatch):
    monkeypatch.delenv("ASE_CORS_ORIGIN_REGEX", raising=False)
    assert settings.cors_origin_regex() is None
    monkeypatch.setenv("ASE_CORS_ORIGIN_REGEX", r"https://.*\.vercel\.app")
    assert settings.cors_origin_regex() == r"https://.*\.vercel\.app"


def test_legacy_hmac_disabled_in_production_without_secret(monkeypatch):
    from api import auth as auth_mod

    monkeypatch.setenv("ASE_PRODUCTION", "1")
    monkeypatch.delenv("ASE_AUTH_SECRET", raising=False)
    assert auth_mod.legacy_hmac_enabled() is False
    monkeypatch.setenv("ASE_AUTH_SECRET", "a-real-production-secret")
    assert auth_mod.legacy_hmac_enabled() is True


def test_max_ws_env(monkeypatch):
    monkeypatch.setenv("ASE_MAX_WS", "3")
    assert settings.max_websocket_connections() == 3
    monkeypatch.setenv("ASE_MAX_WS", "0")
    assert settings.max_websocket_connections() == 1  # clamped


def test_should_start_embedded_worker(monkeypatch):
    monkeypatch.setenv("ASE_LIVE", "1")
    monkeypatch.delenv("ASE_SEPARATE_WORKER", raising=False)
    assert settings.should_start_embedded_worker() is True

    monkeypatch.setenv("ASE_SEPARATE_WORKER", "1")
    assert settings.should_start_embedded_worker() is False

    monkeypatch.setenv("ASE_LIVE", "0")
    monkeypatch.delenv("ASE_SEPARATE_WORKER", raising=False)
    assert settings.should_start_embedded_worker() is False


def test_ws_acquire_respects_cap(monkeypatch):
    monkeypatch.setenv("ASE_MAX_WS", "2")
    assert _acquire_ws() is True
    assert _acquire_ws() is True
    assert _acquire_ws() is False
    _release_ws()
    assert _acquire_ws() is True
    _release_ws()
    _release_ws()
    _release_ws()


def test_live_stream_rejects_when_over_cap(monkeypatch):
    from starlette.websockets import WebSocketDisconnect

    monkeypatch.setenv("ASE_MAX_WS", "1")
    assert _acquire_ws() is True
    client = TestClient(app)
    with pytest.raises(WebSocketDisconnect) as excinfo:
        with client.websocket_connect("/live/stream"):
            pass
    assert excinfo.value.code == 1013
    _release_ws()


def test_health_reports_ws_limit(monkeypatch):
    monkeypatch.setenv("ASE_MAX_WS", "17")
    client = TestClient(app)
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["ws_limit"] == 17
    assert "ws_clients" in body


def test_health_503_when_embedded_worker_dead(monkeypatch):
    monkeypatch.setenv("ASE_LIVE", "1")
    monkeypatch.delenv("ASE_SEPARATE_WORKER", raising=False)
    import api.app as app_mod
    from engine.live_worker import LiveWorker

    dead = LiveWorker()
    monkeypatch.setattr(app_mod, "WORKER", dead)
    client = TestClient(app_mod.app)
    res = client.get("/health")
    assert res.status_code == 503
    assert res.json()["ok"] is False
    assert res.json()["live_worker"]["running"] is False


def test_cors_header_on_health_dev():
    """Middleware was configured at import with DEFAULT_DEV_ORIGINS (ASE_LIVE=0 tests)."""
    client = TestClient(app)
    res = client.options(
        "/health",
        headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    # Starlette CORS answers preflight with 200 when origin allowed
    assert res.status_code in (200, 204)
    assert res.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"
