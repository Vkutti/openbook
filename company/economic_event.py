import random
from company.news_event import MarketEvent


# Balanced macro set with matched |lo|/|hi| ranges
ECONOMIC_TEMPLATES = [
    ("rate_hike", -0.04, -0.02, "Interest rates rose, pressuring valuations"),
    ("rate_cut", 0.02, 0.04, "Interest rates fell, supporting valuations"),
    ("growth_boom", 0.02, 0.05, "Macro growth outlook improved"),
    ("recession_fear", -0.05, -0.02, "Recession fears intensified"),
    ("soft_landing", 0.02, 0.04, "Soft-landing hopes lifted risk assets"),
    ("inflation_spike", -0.04, -0.02, "Inflation unexpectedly spiked"),
    ("jobs_beat", 0.02, 0.04, "Jobs report beat forecasts"),
    ("jobs_miss", -0.04, -0.02, "Jobs report missed forecasts"),
    ("cpi_hot", -0.04, -0.02, "CPI printed hotter than expected"),
    ("cpi_cool", 0.02, 0.04, "CPI cooled more than expected"),
    ("gdp_surge", 0.02, 0.05, "GDP growth surged"),
    ("gdp_stall", -0.05, -0.02, "GDP growth stalled"),
]

# Macro calendar preferred kinds by slot
CALENDAR_SLOT_KINDS = {
    "open_bias": ("soft_landing", "recession_fear", "growth_boom"),
    "midday": ("jobs_beat", "jobs_miss", "cpi_hot", "cpi_cool"),
    "fomc": ("rate_hike", "rate_cut", "soft_landing"),
    "cpi": ("cpi_hot", "cpi_cool", "inflation_spike"),
    "jobs": ("jobs_beat", "jobs_miss"),
    "gdp": ("gdp_surge", "gdp_stall", "growth_boom", "recession_fear"),
}


def apply_economic_event(company, event: MarketEvent):
    """Mild macro shocks to PE and growth; mean-reverting bounds."""
    before_fv = company.fundamental_value

    if event.kind in (
        "rate_hike",
        "rate_cut",
        "inflation_spike",
        "cpi_hot",
        "cpi_cool",
    ):
        company.pe_ratio = max(10.0, min(35.0, company.pe_ratio * (1.0 + event.magnitude * 0.35)))
    elif event.kind in (
        "growth_boom",
        "recession_fear",
        "soft_landing",
        "gdp_surge",
        "gdp_stall",
        "jobs_beat",
        "jobs_miss",
    ):
        company.expected_revenue_growth += event.magnitude * 0.03
        company.expected_revenue_growth = max(-0.05, min(0.12, company.expected_revenue_growth))

    company.update_fundamental_value()

    if before_fv > 0:
        ratio = company.fundamental_value / before_fv
        if ratio > 1.03:
            company.fundamental_value = before_fv * 1.03
        elif ratio < 0.97:
            company.fundamental_value = before_fv * 0.97

    company.sentiment.set(company.sentiment.value + event.magnitude * 0.3)


def apply_economic_to_economy(economy, event: MarketEvent):
    m = event.magnitude
    kind = event.kind
    if kind in ("rate_hike", "rate_cut", "inflation_spike"):
        economy.apply_rate_shock(m)
    if kind in ("cpi_hot", "inflation_spike"):
        economy.apply_macro_scalars(inflation_delta=abs(m) * 0.2, policy_delta=abs(m))
    elif kind == "cpi_cool":
        economy.apply_macro_scalars(inflation_delta=-abs(m) * 0.15, policy_delta=-abs(m) * 0.5)
    if kind in ("jobs_beat", "gdp_surge", "growth_boom", "soft_landing"):
        economy.apply_macro_scalars(
            gdp_delta=abs(m) * 0.1,
            unemployment_delta=-abs(m) * 0.05 if "jobs" in kind else 0.0,
            confidence_delta=abs(m) * 0.3,
        )
        economy.risk_on = max(-1.0, min(1.0, economy.risk_on + abs(m)))
    elif kind in ("jobs_miss", "gdp_stall", "recession_fear"):
        economy.apply_macro_scalars(
            gdp_delta=-abs(m) * 0.1,
            unemployment_delta=abs(m) * 0.05 if "jobs" in kind else 0.0,
            confidence_delta=-abs(m) * 0.3,
        )
        economy.risk_on = max(-1.0, min(1.0, economy.risk_on - abs(m)))
    economy.update_flow_regime()


def generate_economic_event(tick, symbol=None, slot=None):
    if slot and slot in CALENDAR_SLOT_KINDS:
        allowed = set(CALENDAR_SLOT_KINDS[slot])
        templates = [t for t in ECONOMIC_TEMPLATES if t[0] in allowed]
        if not templates:
            templates = ECONOMIC_TEMPLATES
    else:
        templates = ECONOMIC_TEMPLATES
    kind, lo, hi, headline = random.choice(templates)
    magnitude = random.uniform(lo, hi)
    return MarketEvent(
        tick=tick,
        kind=kind,
        magnitude=magnitude,
        headline=headline,
        source="economic",
        symbol=symbol,
    )
