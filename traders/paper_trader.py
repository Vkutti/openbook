"""Human paper account as a duck-typed trader (Phase 4)."""

from __future__ import annotations


class PaperTrader:
    """Passive agent: orders arrive via worker inbound queue, not decide_action."""

    def __init__(self, user_id: str, username: str, money: float, shares: int = 0, symbol: str = "ABC"):
        self.name = f"Paper-{username}"
        self.user_id = user_id
        self.username = username
        self.trader_id = user_id
        self.money = float(money)
        self.shares = int(shares)
        # Free shares by symbol (CLOB uses self.shares for the active symbol).
        self.shares_by_symbol: dict[str, int] = {}
        if shares and symbol:
            self.shares_by_symbol[str(symbol).upper()] = int(shares)
        self.orders = 0
        self.symbol = symbol
        self.order_ttl = 60
        self.average_wait = 10_000  # rarely scheduled by sim pulse
        # Worker skips Postgres/file sync when False (see paper_bridge.sync_all).
        self._paper_dirty = True

    def mark_paper_dirty(self):
        self._paper_dirty = True

    def decide_action(self, market_state):
        return None
