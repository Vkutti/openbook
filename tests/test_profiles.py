from company.profiles_loader import (
    PRIVATE_SEED_KEYS,
    clear_profile_cache,
    load_all_profiles,
    public_slice,
)
from company.competition import CompetitionGraph
from company.competition_event import generate_competition_event, apply_competition_event
from company.company import Company
from main import build_companies, build_traders


def test_profiles_load_32_with_four_per_sector():
    clear_profile_cache()
    profiles = load_all_profiles()
    assert len(profiles) == 32
    by_sector = {}
    for p in profiles.values():
        by_sector.setdefault(p["sector"], 0)
        by_sector[p["sector"]] += 1
    assert all(count == 4 for count in by_sector.values())
    assert "Energy" in by_sector
    assert "ABC" in profiles


def test_public_slice_omits_private_seeds():
    clear_profile_cache()
    profile = load_all_profiles()["ABC"]
    pub = public_slice(profile)
    assert "writeup" in pub and "tagline" in pub
    assert "products" in pub and "rivals" in pub
    for key in PRIVATE_SEED_KEYS:
        assert key not in pub


def test_build_companies_from_profiles():
    companies = build_companies()
    assert len(companies) == 32
    assert companies["ABC"].name == "ABC Incorporated"
    assert getattr(companies["ABC"], "style", None) == "growth"
    assert companies["CRU"].industry == "Energy"


def test_trader_scaling_with_universe():
    companies = build_companies()
    symbols = list(companies.keys())
    traders = build_traders(symbols)
    n = len(symbols)
    mms = [t for t in traders if type(t).__name__ == "MarketMaker"]
    assert len(mms) == 3 * n
    # Discretionary pools should grow with n (not stay at 7-name counts)
    assert len(traders) > 228 + 5 * 7


def test_competition_apply_symmetry():
    clear_profile_cache()
    profiles = load_all_profiles()
    graph = CompetitionGraph(profiles)
    pair = graph.pick_rival_pair()
    assert pair is not None
    a, b = pair
    ca = Company(
        profiles[a]["name"],
        profiles[a]["sector"],
        1e6,
        1e5,
        1e5,
        5e5,
        1e6,
        1_000_000,
        0.3,
        symbol=a,
    )
    cb = Company(
        profiles[b]["name"],
        profiles[b]["sector"],
        1e6,
        1e5,
        1e5,
        5e5,
        1e6,
        1_000_000,
        0.3,
        symbol=b,
    )
    before_a, before_b = ca.fundamental_value, cb.fundamental_value
    event, rival = generate_competition_event(
        0, ca.name, cb.name, a, b, product=profiles[a]["products"][0]
    )
    assert rival == b
    apply_competition_event(ca, event, role="primary")
    apply_competition_event(cb, event, role="rival")
    # Both still finite and near prior (hard caps)
    assert ca.fundamental_value > 0 and cb.fundamental_value > 0
    assert abs(ca.fundamental_value / before_a - 1.0) <= 0.04
    assert abs(cb.fundamental_value / before_b - 1.0) <= 0.04
