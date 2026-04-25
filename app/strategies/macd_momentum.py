"""
Implementación de una estrategia de momentum basada en un indicador MACD simplificado.

Esta estrategia interpreta el momentum a partir del cruce de medias exponenciales
(EMA20 y EMA40) y confirma con la estructura de velas y el volumen relativo en
múltiples temporalidades. Si la EMA20 de 1H supera a la EMA40 y el contexto
intradiario muestra fuerza alcista (velas verdes fuertes, tendencia alcista en 15m y
volumen relativo alto), se genera una señal alcista. De forma simétrica, si
EMA20 está por debajo de EMA40 y el contexto intradiario es bajista, se genera
una señal bajista.  Los stops y objetivos se basan en el ATR para adaptar la
distancia según la volatilidad.
"""

from __future__ import annotations

from typing import List

from .base import BaseStrategy, StrategyResult


class MACDMomentumStrategy(BaseStrategy):
    """Estrategia simplificada de momentum tipo MACD.

    Determina una señal de compra (long) cuando EMA20 supera a EMA40 en 1H, la
    tendencia de 15m es alcista, las velas muestran patrones positivos y el
    volumen relativo acompaña. Genera una señal de venta (short o buy_put)
    cuando EMA20 está por debajo de EMA40, la tendencia intradía es bajista y
    las velas confirman debilidad.  El score pondera las condiciones para
    decidir si la estrategia es válida.
    """

    name = "macd_momentum"

    def evaluate(self, context: dict) -> StrategyResult:
        asset_type = context.get("asset_type", "").lower()
        # Aplicamos a cualquier activo; filtrar si se desea restringir a forex
        f1h = context.get("features_1h")
        f15 = context.get("features_15m")
        price = context.get("last_price", 0.0) or 0.0
        score = 0
        reasons: List[str] = []
        direction = "none"

        # Comprobar que existan features necesarios
        if not f1h or not f15 or not price:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["datos insuficientes"], [])

        # Detectar momentum alcista o bajista por cruce de EMAs
        if f1h.ema20 > f1h.ema40:
            direction = "buy_call" if asset_type in {"stock", "etf"} else "long"
            score += 25
            reasons.append("EMA20 > EMA40 en 1h (momentum alcista)")
        elif f1h.ema20 < f1h.ema40:
            direction = "buy_put" if asset_type in {"stock", "etf"} else "short"
            score += 25
            reasons.append("EMA20 < EMA40 en 1h (momentum bajista)")
        else:
            direction = "none"

        # Confirmar con tendencia en 15m
        if direction.startswith("buy_call") or direction == "long":
            if f15.trend == "bullish":
                score += 20
                reasons.append("tendencia alcista en 15m")
            if f15.candle_pattern in {"strong_green", "hammer"}:
                score += 20
                reasons.append("patrón de vela alcista en 15m")
        elif direction.startswith("buy_put") or direction == "short":
            if f15.trend == "bearish":
                score += 20
                reasons.append("tendencia bajista en 15m")
            if f15.candle_pattern in {"strong_red", "hanger"}:
                score += 20
                reasons.append("patrón de vela bajista en 15m")

        # Volumen relativo
        if f15.rel_volume and f15.rel_volume > 1.05:
            score += 10
            reasons.append("volumen relativo favorable")

        # Régimen general del mercado
        regime = context.get("regime")
        if regime and hasattr(regime, "regime"):
            if direction.startswith("buy_call") or direction == "long":
                if regime.regime in {"trend_bull_clean", "pullback_in_bull"}:
                    score += 10
                    reasons.append("régimen de mercado alcista")
            elif direction.startswith("buy_put") or direction == "short":
                if regime.regime in {"trend_bear_clean", "pullback_in_bear"}:
                    score += 10
                    reasons.append("régimen de mercado bajista")

        valid = score >= 60 and direction != "none"
        entry = price if valid else None
        # Calcular ATR de referencia usando 15m y 1h
        atr_ref = max(getattr(f15, "atr", 0.0), getattr(f1h, "atr", 0.0), 0.01)
        if valid:
            if direction.startswith("buy_call") or direction == "long":
                stop = price - 1.0 * atr_ref
                target_1 = price + 1.5 * atr_ref
                target_2 = price + 2.5 * atr_ref
            else:
                stop = price + 1.0 * atr_ref
                target_1 = price - 1.5 * atr_ref
                target_2 = price - 2.5 * atr_ref
            rr = ((target_1 - entry) / (entry - stop)) if (entry != stop) else None
        else:
            stop = target_1 = target_2 = rr = None

        invalidation: List[str] = []
        if direction.startswith("buy_call") or direction == "long":
            invalidation = [
                "EMA20 cruza por debajo de EMA40",
                "vela roja fuerte en 15m",
                "pérdida de VWAP con volumen",
            ]
        elif direction.startswith("buy_put") or direction == "short":
            invalidation = [
                "EMA20 cruza por encima de EMA40",
                "vela verde fuerte en 15m",
                "recuperación de VWAP con volumen",
            ]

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
            invalidation=invalidation,
        )