from .base import BaseStrategy, StrategyResult


class ForexCardonaHangerStrategy(BaseStrategy):
    """Reversión rápida tipo hanger/hammer para CFDs de forex."""

    name = "forex_cardona_hanger_cfd"

    def evaluate(self, context: dict) -> StrategyResult:
        if context.get("asset_type") != "forex":
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no aplica a este activo"], [])

        f15 = context.get("features_15m")
        f1h = context.get("features_1h")
        f5 = context.get("features_5m") or f15
        price = float(context.get("last_price", 0.0) or 0.0)
        if f15 is None:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no hay datos de 15m"], [])

        atr_ref = max(float(getattr(f15, "atr", 0.0)), float(getattr(f1h, "atr", 0.0) if f1h else 0.0), 0.0005)
        score_buy = 0
        reasons_buy = []
        score_sell = 0
        reasons_sell = []

        if getattr(f15, "candle_pattern", "") == "hammer":
            score_buy += 30
            reasons_buy.append("hammer de reversión en 15m")
        if float(getattr(f5, "distance_to_vwap", 0.0)) > 0:
            score_buy += 10
            reasons_buy.append("precio sobre VWAP")
        if getattr(f1h, "trend", "neutral") != "bearish":
            score_buy += 10
            reasons_buy.append("contexto no abiertamente bajista")
        if float(getattr(f15, "rel_volume", 1.0)) > 1.03:
            score_buy += 10
            reasons_buy.append("volumen de rechazo")

        if getattr(f15, "candle_pattern", "") == "hanger":
            score_sell += 30
            reasons_sell.append("hanger de reversión en 15m")
        if float(getattr(f5, "distance_to_vwap", 0.0)) < 0:
            score_sell += 10
            reasons_sell.append("precio bajo VWAP")
        if getattr(f1h, "trend", "neutral") != "bullish":
            score_sell += 10
            reasons_sell.append("contexto no abiertamente alcista")
        if float(getattr(f15, "rel_volume", 1.0)) > 1.03:
            score_sell += 10
            reasons_sell.append("volumen de rechazo")

        direction = "none"
        score = 0
        reasons = []
        if score_buy >= score_sell and score_buy >= 55:
            direction = "buy"
            score = score_buy
            reasons = reasons_buy
            stop = price - max(0.8 * atr_ref, 0.0007)
            target_1 = price + max(1.3 * atr_ref, 0.0010)
            target_2 = price + max(2.0 * atr_ref, 0.0015)
            rr = ((target_1 - price) / (price - stop)) if price > stop else None
        elif score_sell > score_buy and score_sell >= 55:
            direction = "sell"
            score = score_sell
            reasons = reasons_sell
            stop = price + max(0.8 * atr_ref, 0.0007)
            target_1 = price - max(1.3 * atr_ref, 0.0010)
            target_2 = price - max(2.0 * atr_ref, 0.0015)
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
                "anula la vela de reversión",
                "vuelve a perder/recuperar VWAP en contra",
                "no hay continuidad en la siguiente vela",
            ],
        )
