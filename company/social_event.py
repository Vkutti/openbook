import random
from company.news_event import MarketEvent


# Equal bull/bear templates; matched magnitude ranges
SOCIAL_TEMPLATES = [
    ("viral_hype", 0.03, 0.08, "is trending positively on social media"),
    ("viral_panic", -0.08, -0.03, "is facing a viral backlash online"),
    ("influencer_boost", 0.02, 0.06, "got a high-profile influencer endorsement"),
    ("influencer_hit", -0.06, -0.02, "drew negative influencer coverage"),
    ("rumor_bull", 0.02, 0.04, "is the subject of bullish online rumors"),
    ("rumor_bear", -0.04, -0.02, "is the subject of bearish online rumors"),
    ("consumer_wave", 0.02, 0.06, "saw a consumer enthusiasm wave"),
    ("consumer_boycott", -0.06, -0.02, "faced a consumer boycott campaign"),
    ("labor_unrest", -0.05, -0.02, "dealt with labor unrest headlines"),
    ("viral_product_meme", 0.02, 0.05, "had a product go viral as a meme"),
    ("platform_ban_rumor", -0.05, -0.02, "was hit by platform-ban rumors"),
    ("community_boost", 0.02, 0.04, "earned grassroots community support"),
]


def generate_social_event(tick, company_name="the company", symbol=None, product=None):
    kind, lo, hi, phrase = random.choice(SOCIAL_TEMPLATES)
    magnitude = random.uniform(lo, hi)
    if product and kind == "viral_product_meme":
        headline = f"{company_name}'s {product} went viral as a meme"
    elif product and kind == "viral_hype":
        headline = f"{company_name}'s {product} is trending on social media"
    elif product and kind == "influencer_boost":
        headline = f"{company_name}'s {product} got a high-profile influencer endorsement"
    else:
        headline = f"{company_name} {phrase}"
    return MarketEvent(
        tick=tick,
        kind=kind,
        magnitude=magnitude,
        headline=headline,
        source="social",
        symbol=symbol,
    )


def apply_social_event(company, event: MarketEvent, economy=None):
    """Mostly sentiment; large intensity may nudge growth slightly with hard caps."""
    sensitivity = getattr(company.sector, "sentiment_sensitivity", 1.0)
    company.sentiment.set(company.sentiment.value + event.magnitude * sensitivity * 0.5)

    if abs(event.magnitude) > 0.05:
        company.sentiment.regime = "bullish" if event.magnitude > 0 else "bearish"
        company.sentiment.regime_timer = random.randint(10, 40)
        # Tiny fundamental nudge — capped
        company.expected_revenue_growth += max(-0.01, min(0.01, event.magnitude * 0.05))
        company.expected_revenue_growth = max(-0.05, min(0.15, company.expected_revenue_growth))

    if economy is not None and abs(event.magnitude) > 0.04:
        economy.apply_macro_scalars(confidence_delta=event.magnitude * 0.15)
