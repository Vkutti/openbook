from fastapi.testclient import TestClient

from api.app import app


def test_session_endpoint_always_available():
    client = TestClient(app)
    res = client.get("/session")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["simulation"] is True
    assert body["seed"] is None
    assert "phase" in body
    assert "is_open" in body
    assert "label" in body
    assert "NOT" in body["label"].upper() or "Simulated" in body["label"]
