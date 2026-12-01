"""Live desks should emit news/politics/econ headlines without waiting hours."""

from main import build_companies, build_traders, seed_everything
from company.economy import Economy
from exchange.exchange import Exchange
from simulation.simulation import Simulation


def test_live_desk_events_emit_headlines_on_wall_cadence():
    seed_everything(9)
    companies = build_companies()
    symbols = list(companies.keys())[:6]
    companies = {s: companies[s] for s in symbols}
    sim = Simulation(
        Exchange(),
        build_traders(symbols)[:40],
        companies=companies,
        days=1,
        economy=Economy(0.05),
        seed=9,
        live_mode=True,
    )
    sim.start()
    sim.advance_to(1)
    sim.live_desk_event_every_sec = 0.0  # fire every pulse

    before = len(sim.event_history)
    sources = set()
    for _ in range(16):
        sim._last_live_desk_event_wall = 0.0
        sim.live_pulse(max_traders=16)
        for ev in sim.event_history[before:]:
            sources.add(getattr(ev, "source", None))
        before = len(sim.event_history)

    assert "news" in sources
    assert "economic" in sources or "politics" in sources or "social" in sources
    assert len(sources) >= 3


def test_apply_live_event_cadence_shortens_intervals():
    seed_everything(3)
    companies = build_companies()
    symbols = list(companies.keys())[:4]
    companies = {s: companies[s] for s in symbols}
    sim = Simulation(
        Exchange(),
        build_traders(symbols)[:20],
        companies=companies,
        days=1,
        economy=Economy(0.05),
        seed=3,
        live_mode=False,
    )
    assert sim.news_interval > 100
    sim.live_mode = True
    sim.apply_live_event_cadence()
    assert sim.news_interval <= 10
    assert sim.next_news_event <= sim.current_tick + 5
