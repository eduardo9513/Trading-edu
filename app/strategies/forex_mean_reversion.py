from .base import BaseStrategy, StrategyResult


class ForexMeanReversionStrategy(BaseStrategy):
    """
    Estrategia de reversión a la media para pares de divisas.  Se basa en
    el indicador RSI de 15 minutos para detectar condiciones de
    sobrecompra (rsi>70) o sobreventa (rsi<30).  Una vez detectada una
    condición extrema se buscan confirmaciones adicionales en el
    comportamiento respecto al VWAP y el volumen relativo.  Se emite
    una señal de compra si está sobrevendido y de venta si está
    sobrecomprado.  Los stops y objetivos se calculan con el ATR de
    15 minutos.
    """

    name = "forex_mean_reversion"

    def evaluate(self, context: dict) -> StrategyResult:
        if context.get("asset_type") != "forex":
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no aplica a este activo"], [])
        f15 = context.get("features_15m")
        f5 = context.get("features_5m") or f15
        price = float(context.get("last_price", 0.0) or 0.0)
        if f15 is None:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no hay datos de 15m"], [])

        rsi = float(getattr(f15, "rsi", 50.0))
        rel_vol = float(getattr(f15, "rel_volume", 1.0))
        dist_vwap = float(getattr(f5, "distance_to_vwap", 0.0))
        trend15 = getattr(f15, "trend", "neutral")
        atr_ref = max(float(getattr(f15, "atr", 0.0)), 0.0005)

        score_buy = 0
        reasons_buy: list[str] = []
        score_sell = 0
        reasons_sell: list[str] = []

        # Condición de sobreventa
        if rsi < 30:
            score_buy += 30
            reasons_buy.append(f"RSI bajo ({rsi:.1f}) indica sobreventa")
        # Distancia al VWAP negativa (por debajo) favorece compra
        if dist_vwap < 0:
            score_buy += 20
            reasons_buy.append("precio por debajo del VWAP (potencial rebote)")
        # Volumen alto
        if rel_vol > 1.0:
            score_buy += 15
            reasons_buy.append("volumen relativo alto en 15m")
        # Tendencia micro bajista puede revertir
        if trend15 == "bearish":
            score_buy += 15
            reasons_buy.append("tendencia bajista en 15m susceptible de revertir")

        # Condición de sobrecompra
        if rsi > 70:
            score_sell += 30
            reasons_sell.append(f"RSI alto ({rsi:.1f}) indica sobrecompra")
        # Distancia al VWAP positiva (por encima) favorece venta
        if dist_vwap > 0:
            score_sell += 20
            reasons_sell.append("precio por encima del VWAP (posible reversión)")
        # Volumen alto
        if rel_vol > 1.0:
            score_sell += 15
            reasons_sell.append("volumen relativo alto en 15m")
        # Tendencia micro alcista puede revertir
        if trend15 == "bullish":
            score_sell += 15
            reasons_sell.append("tendencia alcista en 15m susceptible de revertir")

        # Determinar dirección
        direction = "none"
        score = 0
        reasons: list[str] = []
        if score_buy >= score_sell and score_buy >= 62:
            direction = "buy"
            score = score_buy
            reasons = reasons_buy
        elif score_sell > score_buy and score_sell >= 62:
            direction = "sell"
            score = score_sell
            reasons = reasons_sell

        valid = direction != "none"
        entry = price if valid else None
        if valid and direction == "buy":
            stop = price - max(1.0 * atr_ref, 0.0007)
            target_1 = price + max(1.5 * atr_ref, 0.0012)
            target_2 = price + max(2.5 * atr_ref, 0.0020)
            rr = ((target_1 - entry) / (entry - stop)) if entry > stop else None
        elif valid and direction == "sell":
            stop = price + max(1.0 * atr_ref, 0.0007)
            target_1 = price - max(1.5 * atr_ref, 0.0012)
            target_2 = price - max(2.5 * atr_ref, 0.0020)
            rr = ((entry - target_1) / (stop - entry)) if stop > entry else None
        else:
            stop = target_1 = target_2 = rr = None

        return StrategyResult(
            strategy_name=self.name,
            valid=valid,
            score=score,
            direction=direction if valid else "none",
            entry=entry,
            stop=stop,
            target_1=target_1,
            target_2=target_2,
            rr=rr,
            reasons=reasons,
            invalidation=[
                "RSI vuelve a zona neutral",
                "precio se mueve hacia y cruza el VWAP en contra",
                "volumen se desvanece",
            ],
        )