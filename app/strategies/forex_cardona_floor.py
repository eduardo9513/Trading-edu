from .base import BaseStrategy, StrategyResult


class ForexCardonaFloorStrategy(BaseStrategy):
    """Soporte/resistencia fuerte estilo Cardona adaptado a forex CFD."""

    name = "forex_cardona_floor_cfd"

    def evaluate(self, context: dict) -> StrategyResult:
        if context.get("asset_type") != "forex":
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no aplica a este activo"], [])

        f1h = context.get("features_1h")
        f15 = context.get("features_15m")
        f5 = context.get("features_5m") or f15
        price = float(context.get("last_price", 0.0) or 0.0)
        if f1h is None or f15 is None:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no hay datos suficientes"], [])

        atr_ref = max(float(getattr(f15, "atr", 0.0)), float(getattr(f1h, "atr", 0.0)), 0.0005)
        ema100 = float(getattr(f1h, "ema100", 0.0) or 0.0)
        dist_floor = abs(price - ema100) / max(price, 1e-6) if ema100 > 0 else 999

        score_buy = 0
        reasons_buy = []
        score_sell = 0
        reasons_sell = []

        if dist_floor < 0.003:
            score_buy += 20
            reasons_buy.append("precio cerca de soporte fuerte / EMA100")
        if getattr(f15, "candle_pattern", "") in {"hammer", "strong_green"}:
            score_buy += 20
            reasons_buy.append("rebote alcista en 15m")
        if float(getattr(f5, "distance_to_vwap", 0.0)) > 0:
            score_buy += 15
            reasons_buy.append("recupera VWAP")
        if getattr(f1h, "trend", "neutral") == "bullish":
            score_buy += 15
            reasons_buy.append("tendencia alcista 1H")
        if float(getattr(f15, "rel_volume", 1.0)) > 1.03:
            score_buy += 10
            reasons_buy.append("volumen acompaña")

        if dist_floor < 0.003:
            score_sell += 10
            reasons_sell.append("zona relevante lista para rechazo")
        if getattr(f15, "candle_pattern", "") in {"hanger", "strong_red"}:
            score_sell += 20
            reasons_sell.append("rechazo bajista en 15m")
        if float(getattr(f5, "distance_to_vwap", 0.0)) < 0:
            score_sell += 15
            reasons_sell.append("precio bajo VWAP")
        if getattr(f1h, "trend", "neutral") == "bearish":
            score_sell += 15
            reasons_sell.append("tendencia bajista 1H")
        if float(getattr(f15, "rel_volume", 1.0)) > 1.03:
            score_sell += 10
            reasons_sell.append("volumen acompaña")

        direction = "none"
        score = 0
        reasons = []
        if score_buy >= score_sell and score_buy >= 62:
            direction = "buy"
            score = score_buy
            reasons = reasons_buy
            stop = price - max(0.9 * atr_ref, 0.0007)
            target_1 = price + max(1.4 * atr_ref, 0.0012)
            target_2 = price + max(2.2 * atr_ref, 0.0018)
            rr = ((target_1 - price) / (price - stop)) if price > stop else None
        elif score_sell > score_buy and score_sell >= 62:
            direction = "sell"
            score = score_sell
            reasons = reasons_sell
            stop = price + max(0.9 * atr_ref, 0.0007)
            target_1 = price - max(1.4 * atr_ref, 0.0012)
            target_2 = price - max(2.2 * atr_ref, 0.0018)
            rr = ((price - target_1) / (stop - price)) if stop > price else None
        else:
            stop = target_1 = target_2 = rr = None

        return StrategyResult(
            strategy_name=self.name,
            valid=direction != "none",
            score=score,
            direction=direction,
            entry=price if direction != "none" else None,
            stop=stop,
            target_1=target_1,
            target_2=target_2,
            rr=rr,
            reasons=reasons,
            invalidation=[
                "rompe el nivel fuerte con vela expansiva",
                "pierde/recupera VWAP en contra",
                "la reacción se queda sin volumen",
            ],
        )
