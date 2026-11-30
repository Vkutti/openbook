import random


class Economy:
    def __init__(self, risk_free_rate=0.05):
        self.risk_free_rate = risk_free_rate
        self.base_rate = risk_free_rate
        self.risk_on = 0.0
        self.flow_multiplier = 1.0
        # Public-safe macro scalars
        self.gdp_growth = 0.02
        self.inflation = 0.025
        self.unemployment = 0.04
        self.consumer_confidence = 0.55
        self.policy_stance = 0.0  # hawkish (+) / dovish (-)
        self.regime_label = "neutral"

    def _refresh_regime_label(self):
        if self.risk_on >= 0.35 and self.gdp_growth >= 0.015:
            self.regime_label = "risk_on"
        elif self.risk_on <= -0.35 or self.gdp_growth <= 0.0:
            self.regime_label = "risk_off"
        elif self.policy_stance >= 0.4:
            self.regime_label = "hawkish"
        elif self.policy_stance <= -0.4:
            self.regime_label = "dovish"
        elif self.liquidity_label_hint():
            self.regime_label = "tight_liquidity"
        else:
            self.regime_label = "neutral"

    def liquidity_label_hint(self):
        return self.flow_multiplier < 0.7

    def apply_rate_shock(self, magnitude):
        self.risk_free_rate = max(0.0, min(0.12, self.risk_free_rate + magnitude * 0.15))
        self.risk_free_rate += 0.05 * (self.base_rate - self.risk_free_rate)
        self.policy_stance = max(-1.0, min(1.0, self.policy_stance + magnitude * 2.0))
        self._refresh_regime_label()

    def apply_macro_scalars(self, *, gdp_delta=0.0, inflation_delta=0.0,
                            unemployment_delta=0.0, confidence_delta=0.0,
                            policy_delta=0.0):
        self.gdp_growth = max(-0.05, min(0.08, self.gdp_growth + gdp_delta))
        self.inflation = max(0.0, min(0.12, self.inflation + inflation_delta))
        self.unemployment = max(0.02, min(0.15, self.unemployment + unemployment_delta))
        self.consumer_confidence = max(
            0.05, min(0.95, self.consumer_confidence + confidence_delta)
        )
        self.policy_stance = max(-1.0, min(1.0, self.policy_stance + policy_delta))
        self._refresh_regime_label()

    def update_flow_regime(self):
        self.risk_on += random.gauss(0, 0.05)
        # Soft pull from macro
        self.risk_on += 0.02 * (self.gdp_growth - 0.02) * 10
        self.risk_on += 0.01 * (self.consumer_confidence - 0.55)
        self.risk_on = max(-1.0, min(1.0, self.risk_on))
        self.flow_multiplier = max(0.4, min(1.8, 1.0 + 0.4 * self.risk_on))
        self._refresh_regime_label()

    def public_snapshot(self):
        return {
            "regime_label": self.regime_label,
            "flow_multiplier": round(self.flow_multiplier, 4),
            "risk_free_rate": round(self.risk_free_rate, 6),
            "risk_on": round(self.risk_on, 4),
            "gdp_growth": round(self.gdp_growth, 4),
            "inflation": round(self.inflation, 4),
            "unemployment": round(self.unemployment, 4),
            "consumer_confidence": round(self.consumer_confidence, 4),
            "policy_stance": round(self.policy_stance, 4),
        }
