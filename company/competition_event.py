import random
from company.news_event import MarketEvent

COMPETITION_TEMPLATES = [
    ("market_share_win", 0.02, 0.05, "gained share from"),
    ("market_share_loss", -0.05, -0.02, "lost share to"),
    ("price_war", -0.04, -0.02, "entered a price war with"),
    ("patent_suit", -0.04, -0.02, "filed a patent suit against"),
    ("rival_product_launch", -0.04, -0.02, "faced a rival product launch from"),
]


def generate_competition_event(tick, winner_name, loser_name, winner_symbol, loser_symbol, product=None):
    kind, lo, hi, phrase = random.choice(COMPETITION_TEMPLATES)
    magnitude = random.uniform(lo, hi)
    product_bit = f" over {product}" if product else ""
    if kind == "market_share_win":
        headline = f"{winner_name} {phrase} {loser_name}{product_bit}"
        primary_symbol = winner_symbol
        # positive for winner
        if magnitude < 0:
            magnitude = abs(magnitude)
    elif kind == "market_share_loss":
        headline = f"{winner_name} {phrase} {loser_name}{product_bit}"
        primary_symbol = winner_symbol
        if magnitude > 0:
            magnitude = -abs(magnitude)
    elif kind == "price_war":
        headline = f"{winner_name} {phrase} {loser_name}"
        primary_symbol = winner_symbol
        magnitude = -abs(magnitude)
    elif kind == "patent_suit":
        headline = f"{winner_name} {phrase} {loser_name}"
        primary_symbol = winner_symbol
        magnitude = -abs(magnitude) * 0.5  # mild on filer; rival hit separately
    else:  # rival_product_launch — pressure on primary
        headline = f"{winner_name} {phrase} {loser_name}{product_bit}"
        primary_symbol = winner_symbol
        magnitude = -abs(magnitude)

    return MarketEvent(
        tick=tick,
        kind=kind,
        magnitude=magnitude,
        headline=headline,
        source="competition",
        symbol=primary_symbol,
    ), loser_symbol


def apply_competition_event(company, event: MarketEvent, *, role="primary"):
    """Apply opposite nudges for primary vs rival roles."""
    before = company.fundamental_value
    sign = 1.0 if role == "primary" else -1.0
    if event.kind in ("market_share_win", "market_share_loss"):
        # primary magnitude already signed for that company
        signed = event.magnitude if role == "primary" else -event.magnitude
    elif event.kind == "price_war":
        signed = -abs(event.magnitude)  # both hurt
    elif event.kind == "patent_suit":
        signed = event.magnitude if role == "primary" else -abs(event.magnitude)
    else:  # rival_product_launch
        signed = event.magnitude if role == "primary" else abs(event.magnitude)

    impact = max(0.97, min(1.03, 1.0 + signed * 0.5))
    company.revenue *= impact
    company.expected_revenue_growth += signed * 0.015
    company.expected_revenue_growth = max(-0.05, min(0.15, company.expected_revenue_growth))
    company.update_fundamental_value()
    if before > 0:
        ratio = company.fundamental_value / before
        if ratio > 1.03:
            company.fundamental_value = before * 1.03
        elif ratio < 0.97:
            company.fundamental_value = before * 0.97
    company.sentiment.set(company.sentiment.value + signed * 0.35 * sign)
