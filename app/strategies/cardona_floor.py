from .base import BaseStrategy, StrategyResult


class CardonaFloorStrategy(BaseStrategy):
    """
    Estrategia basada en los conceptos de Alejandro Cardona de aprovechar
    rebotes sobre pisos fuertes.  Se busca que el precio se apoye en la
    EMA100 o cerca de la EMA40 en el marco de 1 hora, confirmando con
    velas de reversión en 15 minutos y volumen relativo alto.  La
    estrategia genera una señal de compra de call cuando la tendencia
    general es alcista y el contexto es de rebote técnico.
    """

    name = "cardona_floor_call"

    def evaluate(self, context: dict) -> StrategyResult:
        if context.get("asset_type") not in {"stock", "etf"}:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no aplica a este activo"], [])
        f1h = context.get("features_1h")
        f15 = context.get("features_15m")
        f5 = context.get("features_5m") or f15
        price = float(context.get("last_price", 0.0) or 0.0)
        score = 0
        reasons: list[str] = []

        # Asegurar que tenemos datos de 1h; si no, invalidar
        if f1h is None or f15 is None:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no hay datos suficientes"], [])

        # Condición de precio cerca de EMA100 o EMA40 en 1h
        ema100 = float(getattr(f1h, "ema100", 0.0) or 0.0)
        ema40 = float(getattr(f1h, "ema40", 0.0) or 0.0)
        atr1h = float(getattr(f1h, "atr", 0.0) or 0.0)
        # Distancia absoluta respecto al piso (EMA100 o EMA40)
        if ema100 > 0.0:
            dist_floor = abs(price - ema100) / max(price, 1e-3)
            if dist_floor < 0.003:
                score += 25
                reasons.append("precio cerca de EMA100 (piso fuerte)")
        # Alternativa: usar EMA40 y su distancia almacenada
        dist_ema40 = abs(float(getattr(f1h, "distance_to_ema40", 0.0)))
        if dist_ema40 < max(0.4 * atr1h, 0.001 * max(price, 1.0)):
            score += 20
            reasons.append("precio cercano a EMA40 en 1h")

        # Tendencia alcista en 1h
        if getattr(f1h, "trend", "neutral") == "bullish":
            score += 20
            reasons.append("tendencia alcista en 1h")

        # Confirmación en 15m: martillo o vela verde fuerte
        if f15.candle_pattern in {"hammer", "strong_green"}:
            score += 15
            reasons.append("patrón de reversión en 15m")

        # Volumen relativo elevado
        if float(getattr(f15, "rel_volume", 1.0)) > 1.05:
            score += 10
            reasons.append("volumen relativo alto en 15m")

        # Precio sobre VWAP en 5m/15m
        if float(getattr(f5, "distance_to_vwap", 0.0)) > 0.0:
            score += 10
            reasons.append("precio sobre VWAP")

        # Rango de gap leve o sin gap negativo que degrade el rebote
        if float(getattr(f15, "gap_pct", 0.0)) > -0.5:
            score += 5
            reasons.append("sin gap bajista fuerte que invalide el rebote")

        valid = score >= 65
        atr_ref = max(float(getattr(f15, "atr", 0.0)), float(atr1h), 0.01)
        entry = price if valid else None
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
                "pierde EMA100 con cierre fuerte",
                "retroceso con vela roja fuerte y volumen",
                "gap bajista pronunciado contra tendencia",
            ],
        )