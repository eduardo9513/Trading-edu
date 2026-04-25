from .base import BaseStrategy, StrategyResult


class FxLondonBreakoutStrategy(BaseStrategy):
    name = "fx_london_breakout"

    def evaluate(self, context: dict) -> StrategyResult:
        if context["asset_type"] != "forex":
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no aplica a este activo"], [])

        f15 = context["features_15m"]
        price = context["last_price"]
        score = 0
        reasons = []

        if f15.rel_volume > 1.0:
            score += 20
            reasons.append("actividad creciente")
        if f15.candle_pattern == "strong_green":
            score += 20
            reasons.append("vela expansiva alcista")
        if f15.distance_to_vwap > 0:
            score += 20
            reasons.append("precio sobre VWAP")
        if context["regime"].regime in {"trend_bull_clean", "high_volatility", "range"}:
            score += 10
            reasons.append("régimen utilizable")
        if f15.trend == "bullish":
            score += 20
            reasons.append("sesgo alcista 15m")

        valid = score >= 62
        entry = price if valid else None
        atr_ref = max(f15.atr, 0.0005)
        stop = price - max(1.0 * atr_ref, 0.0007) if valid else None
        target_1 = price + max(1.5 * atr_ref, 0.0012) if valid else None
        target_2 = price + max(2.2 * atr_ref, 0.0018) if valid else None
        rr = ((target_1 - entry) / (entry - stop)) if valid and stop and target_1 and entry > stop else None

        return StrategyResult(
            strategy_name=self.name,
            valid=valid,
            score=score,
            direction="buy" if valid else "none",
            entry=entry,
            stop=stop,
            target_1=target_1,
            target_2=target_2,
            rr=rr,
            reasons=reasons,
            invalidation=["reingresa debajo de VWAP", "rompimiento fallido de la vela señal"],
        )
