"""Rival / substitute graph built from company profiles."""

from __future__ import annotations

import random
from typing import Any


class CompetitionGraph:
    def __init__(self, profiles: dict[str, dict[str, Any]]):
        self.profiles = profiles
        self.rivals = {s: list(p.get("rivals") or []) for s, p in profiles.items()}
        self.substitutes = {
            s: list(p.get("substitutes") or []) for s, p in profiles.items()
        }

    def pick_rival_pair(self) -> tuple[str, str] | None:
        candidates = [s for s, rs in self.rivals.items() if rs]
        if not candidates:
            return None
        symbol = random.choice(candidates)
        rival = random.choice(self.rivals[symbol])
        return symbol, rival

    def pick_substitute_sectors(self) -> tuple[str, str] | None:
        """Return (boost_sector, pressure_sector) from a substitute edge."""
        edges = []
        for sym, subs in self.substitutes.items():
            sector_a = self.profiles[sym]["sector"]
            for other in subs:
                sector_b = self.profiles[other]["sector"]
                if sector_a != sector_b:
                    edges.append((sector_a, sector_b))
        if not edges:
            return None
        return random.choice(edges)

    def display_name(self, symbol: str) -> str:
        return self.profiles[symbol]["name"]

    def product_name(self, symbol: str) -> str | None:
        products = self.profiles[symbol].get("products") or []
        return random.choice(products) if products else None
