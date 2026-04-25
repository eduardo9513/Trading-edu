"""
Estrategia de ruptura de canal Donchian simplificada.

La estrategia identifica la ruptura del rango de las últimas N barras (por defecto
20) en la temporalidad de 1 hora. Si el precio actual supera el máximo de ese
rango, se asume un breakout alcista; si cae por debajo del mínimo, se asume
breakout bajista. Se valida con indicadores de tendencia y volumen relativos
para evitar rupturas falsas. Los stops y objetivos se calculan a partir del ATR
del contexto (15m o 1h) para ajustar a la volatilidad actual.
"""

from __future__ import annotations

from typing import List

import pandas as pd

from .base import BaseStrategy, StrategyResult


class DonchianBreakoutStrategy(BaseStrategy):
    name = "donchian_breakout"

    def __init__(self, lookback: int = 20):
        self.lookback = lookback

    def evaluate(self, context: dict) -> StrategyResult:
        asset_type = context.get("asset_type", "").lower()
        price = context.get("last_price", 0.0) or 0.0
        score = 0
        reasons: List[str] = []
        direction = "none"

        # Acceder a snapshot de 1h para calcular el canal Donchian
        snapshots = context.get("snapshots", {}) or {}
        snap_1h = snapshots.get("1h")
        if not snap_1h or snap_1h.data is None or snap_1h.data.empty:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["datos insuficientes"], [])

        df: pd.DataFrame = snap_1h.data
        # Tomar las últimas N velas. Si hay menos, usar lo disponible
        subset = df.tail(self.lookback)
        max_high = subset["High"].max() if not subset.empty else None
        min_low = subset["Low"].min() if not subset.empty else None
        if max_high is None or min_low is None:
            return StrategyResult(self.name, False, 0, "none", None, None, None, None, None, ["no hay suficientes datos"], [])

        # Determinar si hay ruptura
        if price > max_high:
            direction = "buy_call" if asset_type in {"stock", "etf"} else "long"
            score += 40
            reasons.append(f"precio rompe máximo del canal Donchian ({max_high:.2f})")
        elif price < min_low:
            direction = "buy_put" if asset_type in {"stock", "etf"} else "short"
            score += 40
            reasons.append(f"precio rompe mínimo del canal Donchian ({min_low:.2f})")
        else:
            return StrategyResult(self.name, False, score, "none", None, None, None, None, None, ["no rompe el canal"], [])

        # Confirmar con tendencia y volumen en 15m
        f15 = context.get("features_15m")
        if not f15:
            return StrategyResult(self.name, False, score, "none", None, None, None, None, None, ["faltan features 15m"], [])

        if direction.startswith("buy_call") or direction == "long":
            if f15.trend == "bullish":
                score += 10
                reasons.append("tendencia alcista en 15m")
            if f15.rel_volume and f15.rel_volume > 1.0:
                score += 10
                reasons.append("volumen relativo alto en 15m")
        elif direction.startswith("buy_put") or direction == "short":
            if f15.trend == "bearish":
                score += 10
                reasons.append("tendencia bajista en 15m")
            if f15.rel_volume and f15.rel_volume > 1.0:
                score += 10
                reasons.append("volumen relativo alto en 15m")

        # Régimen general del mercado
        regime = context.get("regime")
        if regime and hasattr(regime, "regime"):
            if direction.startswith("buy_call") or direction == "long":
                if regime.regime in {"trend_bull_clean", "pullback_in_bull"}:
                    score += 10
                    reasons.append("régimen alcista global")
            elif direction.startswith("buy_put") or direction == "short":
                if regime.regime in {"trend_bear_clean", "pullback_in_bear"}:
                    score += 10
                    reasons.append("régimen bajista global")

        valid = score >= 60
        entry = price if valid else None
        f1h = context.get("features_1h")
        atr_ref = 0.0
        if f15:
            atr_ref = max(atr_ref, getattr(f15, "atr", 0.0))
        if f1h:
            atr_ref = max(atr_ref, getattr(f1h, "atr", 0.0))
        atr_ref = max(atr_ref, 0.01)
        if valid:
            if direction.startswith("buy_call") or direction == "long":
                stop = price - 1.0 * atr_ref
                target_1 = price + 1.5 * atr_ref
                target_2 = price + 3.0 * atr_ref
            else:
                stop = price + 1.0 * atr_ref
                target_1 = price - 1.5 * atr_ref
                target_2 = price - 3.0 * atr_ref
            rr = ((target_1 - entry) / (entry - stop)) if (entry != stop) else None
        else:
            stop = target_1 = target_2 = rr = None

        invalidation: List[str] = []
        if direction.startswith("buy_call") or direction == "long":
            invalidation = [
                "regresa al rango del canal",
                "vela roja fuerte con volumen",
                "EMA20 cruza por debajo de EMA40",
            ]
        elif direction.startswith("buy_put") or direction == "short":
            invalidation = [
                "regresa al rango del canal",
                "vela verde fuerte con volumen",
                "EMA20 cruza por encima de EMA40",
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