from .base import BaseStrategy, StrategyResult


class ForexEMATrendStrategy(BaseStrategy):
    """
    Estrategia de tendencia para pares de divisas utilizando medias
    móviles exponenciales.  Busca alinearse con la tendencia marcada
    por la EMA20 y la EMA40 del marco de 1 hora y confirma con
    comportamiento del precio y volumen en 15 minutos.  Para un cruce
    alcista (EMA20>EMA40) se genera una señal de compra; para un cruce
    bajista (EMA20<EMA40) se genera una señal de venta.  El stop y los
    objetivos se calculan en función del ATR de 15 minutos.
    """

    name = "forex_ema_trend"

    def evaluate(self, context: dict) -> StrategyResult:
        if context.get("asset_type") != "forex":
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no aplica a este activo"], [])

        f1h = context.get("features_1h")
        f15 = context.get("features_15m")
        price = float(context.get("last_price", 0.0) or 0.0)
        score_buy = 0
        score_sell = 0
        reasons_buy: list[str] = []
        reasons_sell: list[str] = []

        if f1h is None or f15 is None:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no hay datos suficientes"], [])

        ema20 = float(getattr(f1h, "ema20", 0.0) or 0.0)
        ema40 = float(getattr(f1h, "ema40", 0.0) or 0.0)
        trend15 = getattr(f15, "trend", "neutral")
        rel_vol = float(getattr(f15, "rel_volume", 1.0))
        dist_vwap = float(getattr(f15, "distance_to_vwap", 0.0))
        atr_ref = max(float(getattr(f15, "atr", 0.0)), 0.0005)

        # Evaluación para compra (tendencia alcista)
        if ema20 > ema40:
            score_buy += 25
            reasons_buy.append("EMA20 > EMA40 en 1h (sesgo alcista)")
        if trend15 == "bullish":
            score_buy += 20
            reasons_buy.append("tendencia alcista en 15m")
        if rel_vol > 1.05:
            score_buy += 15
            reasons_buy.append("volumen relativo alto")
        if dist_vwap > 0:
            score_buy += 10
            reasons_buy.append("precio sobre VWAP")

        # Evaluación para venta (tendencia bajista)
        if ema20 < ema40:
            score_sell += 25
            reasons_sell.append("EMA20 < EMA40 en 1h (sesgo bajista)")
        if trend15 == "bearish":
            score_sell += 20
            reasons_sell.append("tendencia bajista en 15m")
        if rel_vol > 1.05:
            score_sell += 15
            reasons_sell.append("volumen relativo alto")
        if dist_vwap < 0:
            score_sell += 10
            reasons_sell.append("precio bajo VWAP")

        # Determinar dirección y validación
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
        # Parámetros de stop y objetivos según dirección
        if valid and direction == "buy":
            stop = price - max(1.0 * atr_ref, 0.0007)
            target_1 = price + max(1.5 * atr_ref, 0.0012)
            target_2 = price + max(2.2 * atr_ref, 0.0018)
            rr = ((target_1 - entry) / (entry - stop)) if entry > stop else None
        elif valid and direction == "sell":
            stop = price + max(1.0 * atr_ref, 0.0007)
            target_1 = price - max(1.5 * atr_ref, 0.0012)
            target_2 = price - max(2.2 * atr_ref, 0.0018)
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
                "EMA20 y EMA40 se cruzan en sentido contrario",
                "volumen se reduce drásticamente",
                "vuelve al VWAP y lo pierde/recupera",  # para compra/venta según corresponda
            ],
        )