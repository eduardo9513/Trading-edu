from .base import BaseStrategy, StrategyResult


class CardonaHangerPutStrategy(BaseStrategy):
    """
    Estrategia bajista basada en el patrón "hanger" descrito por
    Alejandro Cardona【637162031226555†L0-L24】.  Se utiliza cuando una vela de
    15 minutos muestra un cuerpo pequeño y una mecha superior larga,
    indicando que los vendedores han tomado el control.  La operación
    consiste en comprar opciones put (o vender el activo en forex) con
    stops por encima de la vela y objetivos proporcionales al ATR.
    """

    name = "cardona_hanger_put"

    def evaluate(self, context: dict) -> StrategyResult:
        f15 = context.get("features_15m")
        f5 = context.get("features_5m") or f15
        f1h = context.get("features_1h")
        price = float(context.get("last_price", 0.0) or 0.0)
        score = 0
        reasons: list[str] = []

        # Solo aplica a acciones/ETFs; la versión forex se modela aparte como CFD.
        asset_type = context.get("asset_type", "").lower()
        if asset_type not in {"stock", "etf"}:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["activo no compatible"], [])

        if f15 is None:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no hay datos de 15m"], [])

        # Patrón Hanger en 15m
        if f15.candle_pattern == "hanger":
            score += 35
            reasons.append("patrón hanger en 15m (señal de reversión bajista)")

        # Volumen relativamente alto
        if float(getattr(f15, "rel_volume", 1.0)) > 1.05:
            score += 15
            reasons.append("volumen elevado en 15m")

        # Tendencia bajista en 15m o 1h
        if getattr(f15, "trend", "neutral") == "bearish":
            score += 15
            reasons.append("tendencia bajista en 15m")
        if f1h is not None and getattr(f1h, "trend", "neutral") == "bearish":
            score += 10
            reasons.append("tendencia bajista en 1h")

        # Precio bajo VWAP (confirmación de presión vendedora)
        if float(getattr(f5, "distance_to_vwap", 0.0)) < 0.0:
            score += 15
            reasons.append("precio bajo VWAP")

        # Gap al alza previo puede incrementar la oportunidad si se llena rápidamente
        if float(getattr(f15, "gap_pct", 0.0)) > 0.2:
            score += 5
            reasons.append("gap alcista previo; potencial de llenado de gap")

        valid = score >= 65
        atr_ref = max(float(getattr(f15, "atr", 0.0)), float(getattr(f1h, "atr", 0.0) if f1h else 0.0), 0.01)
        entry = price if valid else None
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
            invalidation=[
                "recupera VWAP con vela verde fuerte",
                "rompe máximo de la vela hanger",
                "volumen comprador creciente en contra",
            ],
        )