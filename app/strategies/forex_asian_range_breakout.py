from .base import BaseStrategy, StrategyResult


class ForexAsianRangeBreakoutStrategy(BaseStrategy):
    """Breakout de rango reciente para simular la ruptura de sesión asiática."""

    name = "forex_asian_range_breakout_cfd"

    def evaluate(self, context: dict) -> StrategyResult:
        if context.get("asset_type") != "forex":
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no aplica a este activo"], [])
        snap = (context.get("snapshots") or {}).get("15m")
        f15 = context.get("features_15m")
        f1h = context.get("features_1h")
        price = float(context.get("last_price", 0.0) or 0.0)
        if snap is None or snap.data is None or len(snap.data) < 30 or f15 is None:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["sin histórico 15m suficiente"], [])

        df = snap.data.tail(24)
        prior_range = df.iloc[:-4]
        recent = df.iloc[-1]
        high_range = float(prior_range["High"].max())
        low_range = float(prior_range["Low"].min())
        atr_ref = max(float(getattr(f15, "atr", 0.0)), float(getattr(f1h, "atr", 0.0) if f1h else 0.0), 0.0005)

        score_buy = 0
        reasons_buy = []
        score_sell = 0
        reasons_sell = []

        if price > high_range:
            score_buy += 35
            reasons_buy.append("rompe máximo del rango reciente")
        if getattr(f15, "candle_pattern", "") == "strong_green":
            score_buy += 15
            reasons_buy.append("vela expansiva alcista")
        if float(getattr(f15, "rel_volume", 1.0)) > 1.05:
            score_buy += 10
            reasons_buy.append("volumen acompaña")
        if float(getattr(f15, "distance_to_vwap", 0.0)) > 0:
            score_buy += 10
            reasons_buy.append("precio sobre VWAP")
        if getattr(f1h, "trend", "neutral") == "bullish":
            score_buy += 10
            reasons_buy.append("sesgo alcista 1H")

        if price < low_range:
            score_sell += 35
            reasons_sell.append("rompe mínimo del rango reciente")
        if getattr(f15, "candle_pattern", "") == "strong_red":
            score_sell += 15
            reasons_sell.append("vela expansiva bajista")
        if float(getattr(f15, "rel_volume", 1.0)) > 1.05:
            score_sell += 10
            reasons_sell.append("volumen acompaña")
        if float(getattr(f15, "distance_to_vwap", 0.0)) < 0:
            score_sell += 10
            reasons_sell.append("precio bajo VWAP")
        if getattr(f1h, "trend", "neutral") == "bearish":
            score_sell += 10
            reasons_sell.append("sesgo bajista 1H")

        direction = "none"
        score = 0
        reasons = []
        if score_buy >= score_sell and score_buy >= 62:
            direction = "buy"
            score = score_buy
            reasons = reasons_buy
            stop = max(low_range, price - max(0.9 * atr_ref, 0.0008))
            target_1 = price + max((high_range - low_range), 1.5 * atr_ref)
            target_2 = price + max(1.5 * (high_range - low_range), 2.3 * atr_ref)
            rr = ((target_1 - price) / (price - stop)) if price > stop else None
        elif score_sell > score_buy and score_sell >= 62:
            direction = "sell"
            score = score_sell
            reasons = reasons_sell
            stop = min(high_range, price + max(0.9 * atr_ref, 0.0008))
            target_1 = price - max((high_range - low_range), 1.5 * atr_ref)
            target_2 = price - max(1.5 * (high_range - low_range), 2.3 * atr_ref)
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
                "reingresa al rango con cierre fuerte",
                "falla la continuidad tras la ruptura",
                "pierde/recupera VWAP en contra",
            ],
        )
