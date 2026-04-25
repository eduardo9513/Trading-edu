from .base import BaseStrategy, StrategyResult


class GapFloorBreakPutStrategy(BaseStrategy):
    name = "gap_floor_break_put"

    def evaluate(self, context: dict) -> StrategyResult:
        f5 = context.get("features_5m") or context["features_15m"]
        f15 = context["features_15m"]
        price = context["last_price"]
        score = 0
        reasons = []

        if f15.gap_pct > 0.2:
            score += 20
            reasons.append("hubo gap al alza previo")
        if f5.candle_pattern == "strong_red":
            score += 25
            reasons.append("vela roja fuerte en 5m")
        if f5.distance_to_vwap < 0:
            score += 15
            reasons.append("precio bajo VWAP")
        if f5.rel_volume > 1.05:
            score += 10
            reasons.append("volumen acompaña")
        if context["regime"].regime in {"trend_bear_clean", "high_volatility", "range"}:
            score += 10
            reasons.append("régimen compatible")
        if f15.trend == "bearish":
            score += 20
            reasons.append("sesgo bajista en 15m")

        valid = score >= 65
        entry = price if valid else None
        atr_ref = max(f5.atr, f15.atr, 0.01)
        stop = price + max(0.8 * atr_ref, 0.2) if valid else None
        target_1 = price - max(1.5 * atr_ref, 0.3) if valid else None
        target_2 = price - max(2.5 * atr_ref, 0.5) if valid else None
        rr = ((entry - target_1) / (stop - entry)) if valid and stop and target_1 and stop > entry else None

        return StrategyResult(
            strategy_name=self.name,
            valid=valid,
            score=score,
            direction="buy_put" if valid else "none",
            entry=entry,
            stop=stop,
            target_1=target_1,
            target_2=target_2,
            rr=rr,
            reasons=reasons,
            invalidation=["recupera VWAP", "vela alcista fuerte contra tendencia", "volumen de ruptura se seca"],
        )
