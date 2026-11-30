import random
from company.news_event import MarketEvent

# Balanced politics set
POLITICS_TEMPLATES = [
    ("election_shock", -0.04, -0.02, "Election uncertainty rattled policy outlook"),
    ("regulation_tighten", -0.04, -0.02, "Regulators signaled tighter oversight"),
    ("regulation_ease", 0.02, 0.04, "Regulators floated lighter compliance rules"),
    ("tariff_hike", -0.04, -0.02, "New tariffs raised input-cost fears"),
    ("tariff_cut", 0.02, 0.04, "Tariff relief improved trade outlook"),
    ("fiscal_stimulus", 0.02, 0.05, "Fiscal stimulus package boosted growth hopes"),
    ("austerity", -0.05, -0.02, "Austerity measures weighed on demand forecasts"),
    ("antitrust_probe", -0.04, -0.02, "opened an antitrust investigation into"),
    ("subsidy_grant", 0.02, 0.04, "won a government subsidy for strategic capacity"),
    ("trade_deal", 0.02, 0.04, "A new trade deal lifted cross-border demand hopes"),
]


def generate_politics_event(tick, company=None, sector=None):
    kind, lo, hi, phrase = random.choice(POLITICS_TEMPLATES)
    magnitude = random.uniform(lo, hi)
    symbol = None
    sector_name = sector
    if kind in ("antitrust_probe", "subsidy_grant") and company is not None:
        symbol = company.symbol
        sector_name = company.industry
        name = company.name
        headline = f"Authorities {phrase} {name}" if kind == "antitrust_probe" else f"{name} {phrase}"
    else:
        headline = phrase
    return MarketEvent(
        tick=tick,
        kind=kind,
        magnitude=magnitude,
        headline=headline,
        source="politics",
        symbol=symbol,
        sector=sector_name,
    )


def apply_politics_to_economy(economy, event: MarketEvent):
    kind = event.kind
    m = event.magnitude
    if kind in ("rate_hike",):  # unused but safe
        economy.apply_rate_shock(m)
    elif kind == "fiscal_stimulus":
        economy.apply_macro_scalars(
            gdp_delta=abs(m) * 0.15,
            confidence_delta=abs(m) * 0.4,
            policy_delta=-abs(m),
        )
        economy.risk_on = max(-1.0, min(1.0, economy.risk_on + abs(m)))
    elif kind == "austerity":
        economy.apply_macro_scalars(
            gdp_delta=-abs(m) * 0.15,
            confidence_delta=-abs(m) * 0.4,
            policy_delta=abs(m) * 0.5,
        )
        economy.risk_on = max(-1.0, min(1.0, economy.risk_on - abs(m)))
    elif kind == "election_shock":
        economy.apply_macro_scalars(confidence_delta=-abs(m) * 0.5, policy_delta=m)
    elif kind in ("regulation_tighten", "tariff_hike"):
        economy.apply_macro_scalars(
            inflation_delta=abs(m) * 0.1 if kind == "tariff_hike" else 0.0,
            gdp_delta=-abs(m) * 0.05,
            policy_delta=abs(m),
        )
    elif kind in ("regulation_ease", "tariff_cut", "trade_deal"):
        economy.apply_macro_scalars(
            gdp_delta=abs(m) * 0.05,
            confidence_delta=abs(m) * 0.2,
            policy_delta=-abs(m) * 0.5,
        )
    elif kind == "subsidy_grant":
        economy.apply_macro_scalars(gdp_delta=abs(m) * 0.03, policy_delta=-abs(m) * 0.2)
    elif kind == "antitrust_probe":
        economy.apply_macro_scalars(confidence_delta=-abs(m) * 0.1, policy_delta=abs(m) * 0.3)
    economy.update_flow_regime()


def apply_politics_event(company, event: MarketEvent):
    before = company.fundamental_value
    impact = max(0.97, min(1.03, 1.0 + event.magnitude * 0.5))
    if event.kind in ("antitrust_probe", "regulation_tighten", "tariff_hike", "austerity"):
        company.expected_revenue_growth += event.magnitude * 0.02
        company.revenue *= impact
    elif event.kind in ("subsidy_grant", "regulation_ease", "tariff_cut", "fiscal_stimulus"):
        company.expected_revenue_growth += event.magnitude * 0.02
        company.earnings *= impact
    else:
        company.sentiment.set(company.sentiment.value + event.magnitude * 0.25)
        company.update_fundamental_value()
        return

    company.expected_revenue_growth = max(-0.05, min(0.15, company.expected_revenue_growth))
    company.update_fundamental_value()
    if before > 0:
        ratio = company.fundamental_value / before
        if ratio > 1.03:
            company.fundamental_value = before * 1.03
        elif ratio < 0.97:
            company.fundamental_value = before * 0.97
    company.sentiment.set(company.sentiment.value + event.magnitude * 0.3)
