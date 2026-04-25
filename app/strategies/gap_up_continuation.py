from .base import BaseStrategy, StrategyResult


class GapUpContinuationStrategy(BaseStrategy):
    name = "gap_up_continuation_call"

    def evaluate(self, context: dict) -> StrategyResult:
        f15 = context["features_15m"]
        price = context["last_price"]
        score = 0
        reasons = []

        if f15.gap_pct > 0.25:
            score += 30
            reasons.append(f"Fuerte gap institucional al alza ({round(f15.gap_pct, 2)}%)")
        if f15.candle_pattern == "strong_green":
            score += 25
            reasons.append("vela verde sólida y expansiva")
        if f15.rel_volume > 1.15:
            score += 15
            reasons.append("volumen de apertura inusualmente alto")
        if f15.trend == "bullish":
            score += 10
            reasons.append("tendencia micro a favor")
        if f15.distance_to_vwap > 0:
            score += 10
            reasons.append("precio sosteniéndose sobre el VWAP")

        valid = score >= 65
        entry = price if valid else None
        atr_ref = max(f15.atr, 0.01)
        stop = price - max(1.0 * atr_ref, 0.4) if valid else None
        target_1 = price + max(1.5 * atr_ref, 0.6) if valid else None
        target_2 = price + max(2.5 * atr_ref, 1.0) if valid else None
        rr = ((target_1 - entry) / (entry - stop)) if valid and stop and target_1 and entry > stop else None

        return StrategyResult(
            strategy_name=self.name,
            valid=valid,
            score=score,
            direction="buy_call" if valid else "none",
            entry=entry,
            stop=stop,
            target_1=target_1,
            target_2=target_2,
            rr=rr,
            reasons=reasons,
            invalidation=[
                "aparece una vela roja que rompe el piso de la primera vela verde",
                "el volumen se seca rápidamente",
            ],
        )
