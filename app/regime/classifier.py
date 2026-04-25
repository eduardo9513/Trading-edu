from dataclasses import dataclass

@dataclass
class RegimeState:
    symbol: str
    regime: str
    confidence: float
    reasons: list[str]

class RegimeClassifier:
    def classify(self, context: dict) -> RegimeState:
        f1d = context["features_1d"]
        f1h = context["features_1h"]
        reasons = []

        if f1h.ema20 > f1h.ema40 > f1h.ema100 and f1h.trend == "bullish":
            if abs(f1h.distance_to_ema40) < max(0.5 * f1h.atr, 0.01):
                reasons.append("pullback sobre estructura alcista")
                return RegimeState(f1h.symbol, "pullback_in_bull", 0.82, reasons)
            reasons.append("alineación alcista limpia")
            return RegimeState(f1h.symbol, "trend_bull_clean", 0.80, reasons)

        if f1h.ema20 < f1h.ema40 < f1h.ema100 and f1h.trend == "bearish":
            reasons.append("alineación bajista limpia")
            return RegimeState(f1h.symbol, "trend_bear_clean", 0.80, reasons)

        if f1h.atr > f1d.atr * 1.3:
            reasons.append("volatilidad intradía alta")
            return RegimeState(f1h.symbol, "high_volatility", 0.74, reasons)

        reasons.append("sin dirección clara")
        return RegimeState(f1h.symbol, "range", 0.60, reasons)
