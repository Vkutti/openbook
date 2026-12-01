"""Perf: single-pass desk bundle + composite endpoint."""

from fastapi.testclient import TestClient

from api.app import app
from api.live_cache import build_desk_bundle, clear_live_cache


client = TestClient(app)


def test_live_composite_and_snapshot_contract():
    clear_live_cache()
    snap = client.get("/live/snapshot?tape_limit=10")
    assert snap.status_code in (200, 503)
    if snap.status_code != 200:
        return
    body = snap.json()
    assert "books" in body
    assert "strategies" in body
    assert body.get("seed") is None
    blob = snap.text.lower()
    for banned in ("fundamental_value", "fundamental_price", "magnitude"):
        assert banned not in blob

    comp = client.get("/live/composite")
    assert comp.status_code in (200, 503)
    if comp.status_code == 200:
        c = comp.json()
        assert "points" in c
        assert "movers" in c
        assert c.get("seed") is None
