"""Live intra-minute pulse keeps the desk moving without advancing sim minutes."""

from main import build_companies, build_traders, seed_everything
from company.economy import Economy
from exchange.exchange import Exchange
from simulation.simulation import Simulation


def test_live_pulse_generates_activity_without_advancing_minute():
    seed_everything(7)
    companies = build_companies()
    # Smaller trader set for unit speed — still exercises pulse path
    symbols = list(companies.keys())[:4]
    companies = {s: companies[s] for s in symbols}
    traders = build_traders(symbols)
    sim = Simulation(
        Exchange(),
        traders,
        companies=companies,
        days=1,
        economy=Economy(0.05),
        live_mode=True,
        seed=7,
    )
    sim.start()
    sim.advance_to(1)
    tick_before = sim.current_tick
    trades_before = len(sim.exchange.trade_history)

    dirty = set()
    for _ in range(20):
        dirty |= sim.live_pulse(max_traders=64)

    assert sim.current_tick == tick_before
    assert sim.live_seq >= 20
    # Some book pressure or trades should appear
    assert dirty or len(sim.exchange.trade_history) > trades_before
