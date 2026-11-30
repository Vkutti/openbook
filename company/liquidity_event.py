import random
from company.news_event import MarketEvent

LIQUIDITY_TEMPLATES = [
    ("liquidity_dryup", 0.03, 0.08, "Market liquidity thinned; dealers stepped back"),
    ("liquidity_flood", -0.06, -0.02, "Liquidity improved as risk appetite returned"),
    ("liquidity_recover", -0.05, -0.02, "Liquidity conditions normalized after stress"),
]


def generate_liquidity_event(tick, prefer_recover=False):
    if prefer_recover:
        templates = [t for t in LIQUIDITY_TEMPLATES if t[0] == "liquidity_recover"]
    else:
        templates = [t for t in LIQUIDITY_TEMPLATES if t[0] != "liquidity_recover"]
    kind, lo, hi, headline = random.choice(templates)
    magnitude = random.uniform(lo, hi)
    return MarketEvent(
        tick=tick,
        kind=kind,
        magnitude=magnitude,
        headline=headline,
        source="liquidity",
        symbol=None,
    )


def stress_multiplier_from_event(event):
    if event.kind == "liquidity_dryup":
        return 1.0 + abs(event.magnitude) * 8.0
    # flood / recover ease stress
    return max(0.6, 1.0 - abs(event.magnitude) * 4.0)


def duration_from_event(event):
    if event.kind == "liquidity_dryup":
        return random.randint(40, 90)
    if event.kind == "liquidity_recover":
        return random.randint(15, 35)
    return random.randint(20, 60)
