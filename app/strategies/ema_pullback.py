from .base import BaseStrategy, StrategyResult


class Ema40PullbackStrategy(BaseStrategy):
    name = "ema40_pullback_1h"

    def evaluate(self, context: dict) -> StrategyResult:
        if context.get("asset_type") not in {"stock", "etf"}:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no aplica a este activo"], [])
        f1h = context["features_1h"]
        f15 = context["features_15m"]
        price = context["last_price"]
        score = 0
        reasons = []

        if f1h.ema20 > f1h.ema40:
            score += 20
            reasons.append("EMA20 > EMA40 en 1h")
        if f1h.trend == "bullish":
            score += 20
            reasons.append("tendencia alcista en 1h")
        if abs(f1h.distance_to_ema40) < max(0.4 * f1h.atr, 0.001 * max(price, 1.0)):
            score += 20
            reasons.append("precio cerca de EMA40")
        if f15.candle_pattern in {"strong_green", "hammer"}:
            score += 20
            reasons.append("reacción alcista en 15m")
        if f15.rel_volume > 1.05:
            score += 10
            reasons.append("volumen relativo favorable")
        if context["regime"].regime in {"pullback_in_bull", "trend_bull_clean"}:
            score += 10
            reasons.append("régimen compatible")

        valid = score >= 65
        entry = price if valid else None
        atr_ref = max(f15.atr, f1h.atr, 0.01)
        stop = price - max(0.8 * atr_ref, 0.2) if valid else None
        target_1 = price + max(1.5 * atr_ref, 0.3) if valid else None
        target_2 = price + max(2.5 * atr_ref, 0.5) if valid else None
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
                "pierde EMA40 con cierre fuerte",
                "pierde VWAP con volumen",
                "rechazo fuerte en resistencia",
            ],
        )
