from .base import BaseStrategy, StrategyResult


class CardonaMACrossStrategy(BaseStrategy):
    """
    Estrategia Cardona para ruptura de la EMA40.  Se busca que la EMA20
    cruce por encima de la EMA40 en el marco de 1 hora, acompañada de
    confirmación alcista en 15 minutos.  Esta estrategia se alinea con
    el concepto de cambio de tendencia y continuación impulsiva.
    """

    name = "cardona_ma40_cross_call"

    def evaluate(self, context: dict) -> StrategyResult:
        if context.get("asset_type") not in {"stock", "etf"}:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no aplica a este activo"], [])
        f1h = context.get("features_1h")
        f15 = context.get("features_15m")
        price = float(context.get("last_price", 0.0) or 0.0)
        score = 0
        reasons: list[str] = []

        if f1h is None or f15 is None:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no hay datos suficientes"], [])

        ema20 = float(getattr(f1h, "ema20", 0.0) or 0.0)
        ema40 = float(getattr(f1h, "ema40", 0.0) or 0.0)
        atr1h = float(getattr(f1h, "atr", 0.0) or 0.0)

        # Cruce alcista EMA20 > EMA40
        if ema20 > ema40:
            score += 25
            reasons.append("EMA20 cruza por encima de EMA40 en 1h")

        # Tendencia alcista en 1h
        if getattr(f1h, "trend", "neutral") == "bullish":
            score += 20
            reasons.append("tendencia alcista en 1h")

        # Precio cerca de EMA40 (pullback durante el cruce)
        dist_ema40 = abs(float(getattr(f1h, "distance_to_ema40", 0.0)))
        if dist_ema40 < max(0.5 * atr1h, 0.001 * max(price, 1.0)):
            score += 15
            reasons.append("precio cercano a EMA40 tras el cruce")

        # Confirmación en 15m: vela verde fuerte o martillo
        if f15.candle_pattern in {"strong_green", "hammer"}:
            score += 15
            reasons.append("patrón alcista en 15m")

        # Volumen en 15m
        if float(getattr(f15, "rel_volume", 1.0)) > 1.05:
            score += 10
            reasons.append("volumen elevado en 15m")

        # Precio sobre VWAP
        if float(getattr(f15, "distance_to_vwap", 0.0)) > 0.0:
            score += 5
            reasons.append("precio sobre VWAP")

        valid = score >= 65
        atr_ref = max(float(getattr(f15, "atr", 0.0)), atr1h, 0.01)
        entry = price if valid else None
        stop = price - max(0.6 * atr_ref, 0.15) if valid else None
        target_1 = price + max(1.4 * atr_ref, 0.25) if valid else None
        target_2 = price + max(2.2 * atr_ref, 0.4) if valid else None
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
                "EMA20 vuelve a cruzar por debajo de EMA40",
                "pérdida de soporte o resistencia intradía con volumen",
                "vela roja expansiva en 15m",
            ],
        )