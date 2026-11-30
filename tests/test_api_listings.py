from fastapi.testclient import TestClient

from api.app import app


client = TestClient(app)


def test_live_listings_public_contract():
    res = client.get("/live/listings")
    assert res.status_code == 200
    body = res.json()
    assert body["count"] == 32
    assert len(body["listings"]) == 32
    sample = body["listings"][0]
    assert "writeup" in sample and "tagline" in sample
    assert "symbol" in sample and "sector" in sample
    blob = res.text
    for banned in ("cash", "debt", "earnings", "revenue", "book", "dividend_yield", "fundamental_value", "magnitude"):
        assert f'"{banned}"' not in blob


def test_live_listing_detail():
    res = client.get("/live/listings/ABC")
    assert res.status_code == 200
    listing = res.json()["listing"]
    assert listing["symbol"] == "ABC"
    assert "Atlas" in " ".join(listing.get("products") or []) or "writeup" in listing


def test_live_economy_shape():
    res = client.get("/live/economy")
    assert res.status_code == 200
    eco = res.json()["economy"]
    for key in (
        "regime_label",
        "flow_multiplier",
        "risk_free_rate",
        "gdp_growth",
        "inflation",
        "unemployment",
        "consumer_confidence",
        "policy_stance",
    ):
        assert key in eco
    blob = res.text.lower()
    for banned in (
        "fundamental_value",
        "fundamental_price",
        "magnitude",
        '"seed"',
        "earnings",
        "book_value",
    ):
        assert banned not in blob


def test_live_strategies_public_contract():
    res = client.get("/live/strategies")
    # 200 when a live day exists; 503 when cold — both must stay observation-safe
    assert res.status_code in (200, 503)
    if res.status_code != 200:
        return
    body = res.json()
    assert "strategies" in body
    assert isinstance(body["strategies"], list)
    for row in body["strategies"]:
        assert set(row.keys()) <= {
            "type",
            "trades",
            "buys",
            "sells",
            "volume",
            "notional",
        }
        assert "type" in row
    blob = res.text.lower()
    for banned in (
        "fundamental_value",
        "fundamental_price",
        "magnitude",
        '"seed"',
        "trader_id",
        "wallet",
        "cash",
        "fv_bias",
    ):
        assert banned not in blob
