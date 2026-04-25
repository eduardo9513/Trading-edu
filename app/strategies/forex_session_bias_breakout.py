from .base import BaseStrategy, StrategyResult


class ForexSessionBiasBreakoutStrategy(BaseStrategy):
    """Sesgo 1H + ruptura 15m, orientada a CFDs de forex."""

    name = "forex_session_bias_breakout_cfd"

    def evaluate(self, context: dict) -> StrategyResult:
        if context.get("asset_type") != "forex":
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no aplica a este activo"], [])
        snap = (context.get("snapshots") or {}).get("15m")
        f15 = context.get("features_15m")
        f1h = context.get("features_1h")
        price = float(context.get("last_price", 0.0) or 0.0)
        if snap is None or snap.data is None or len(snap.data) < 25 or f15 is None or f1h is None:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["sin datos suficientes"], [])

        df = snap.data.tail(20)
        prev_high = float(df.iloc[:-1]["High"].max())
        prev_low = float(df.iloc[:-1]["Low"].min())
        atr_ref = max(float(getattr(f15, "atr", 0.0)), float(getattr(f1h, "atr", 0.0)), 0.0005)
        score_buy = 0
        reasons_buy = []
        score_sell = 0
        reasons_sell = []

        if getattr(f1h, "trend", "neutral") == "bullish":
            score_buy += 20
            reasons_buy.append("sesgo alcista 1H")
        if price > prev_high:
            score_buy += 25
            reasons_buy.append("rompe máximo previo 15m")
        if getattr(f15, "candle_pattern", "") == "strong_green":
            score_buy += 15
            reasons_buy.append("vela verde de expansión")
        if float(getattr(f15, "distance_to_vwap", 0.0)) > 0:
            score_buy += 10
            reasons_buy.append("precio sobre VWAP")
        if float(getattr(f15, "rel_volume", 1.0)) > 1.03:
            score_buy += 10
            reasons_buy.append("volumen acompaña")

        if getattr(f1h, "trend", "neutral") == "bearish":
            score_sell += 20
            reasons_sell.append("sesgo bajista 1H")
        if price < prev_low:
            score_sell += 25
            reasons_sell.append("rompe mínimo previo 15m")
        if getattr(f15, "candle_pattern", "") == "strong_red":
            score_sell += 15
            reasons_sell.append("vela roja de expansión")
        if float(getattr(f15, "distance_to_vwap", 0.0)) < 0:
            score_sell += 10
            reasons_sell.append("precio bajo VWAP")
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
            stop = price - max(0.9 * atr_ref, 0.0008)
            target_1 = price + max(1.6 * atr_ref, 0.0012)
            target_2 = price + max(2.5 * atr_ref, 0.0018)
            rr = ((target_1 - price) / (price - stop)) if price > stop else None
        elif score_sell > score_buy and score_sell >= 62:
            direction = "sell"
            score = score_sell
            reasons = reasons_sell
            stop = price + max(0.9 * atr_ref, 0.0008)
            target_1 = price - max(1.6 * atr_ref, 0.0012)
            target_2 = price - max(2.5 * atr_ref, 0.0018)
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
                "pierde la ruptura y reingresa al rango",
                "rechazo inmediato del nivel roto",
                "falta de continuación en 1-2 velas",
            ],
        )
