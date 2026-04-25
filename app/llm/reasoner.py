import json
import os
from typing import Any

try:
    from google import genai
    from google.genai import types
except Exception:  # pragma: no cover - optional dependency
    genai = None
    types = None

from app.utils.enums import Decision
from app.memory.trade_memory import TradeMemory
from app.risk.no_trade import NoTradeEngine


class GeminiReasoner:
    def __init__(self, api_key: str | None):
        self.api_key = api_key
        self.client = None
        if api_key and genai is not None:
            try:
                self.client = genai.Client(api_key=api_key)
            except Exception:
                self.client = None

        self.schema = {
            "type": "object",
            "properties": {
                "decision": {"type": "string", "enum": ["enter_now", "wait_confirmation", "no_trade"]},
                "confidence": {"type": "number"},
                "analysis": {"type": "string"},
                "macro_conflict": {"type": "boolean"},
            },
            "required": ["decision", "confidence", "analysis", "macro_conflict"],
        }

    def reason(self, context: dict, strategy_results: list, risk_config: dict) -> dict:
        best = strategy_results[0]

        if not best.valid:
            return self._build_response(context, best, Decision.NO_TRADE.value, 0.0, ["Descartado por matemáticas (puntaje bajo)"], risk_config)

        veto, razon_veto = NoTradeEngine().evaluate(context, best.direction)
        if veto:
            return self._build_response(context, best, Decision.NO_TRADE.value, 0.0, [razon_veto], risk_config)

        memory = TradeMemory().get_similar_cases(best.strategy_name, context["regime"].regime)
        if self.client is None or types is None:
            decision, confidence, analysis, macro_conflict = self._fallback_reason(best, context, memory)
            reasons = best.reasons + [f"🗣️ Opinión IA: {analysis}"]
            if macro_conflict:
                reasons.append("⚠️ IA detectó conflicto con noticias/macroeconómico.")
            return self._finalize(context, best, decision, confidence, reasons, risk_config)

        prompt = self._build_prompt(context, best, memory)
        try:
            response = self.client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_json_schema=self.schema,
                    temperature=0.1,
                ),
            )
            payload = json.loads(response.text)
            decision = payload.get("decision", Decision.WAIT_CONFIRMATION.value)
            confidence = float(payload.get("confidence", 0.5))
            analysis = payload.get("analysis", "Análisis no disponible.")
            macro_conflict = bool(payload.get("macro_conflict", False))
        except Exception as e:
            decision, confidence, analysis, macro_conflict = self._fallback_reason(best, context, memory, error=str(e))

        reasons = best.reasons + [f"🗣️ Opinión IA: {analysis}"]
        if macro_conflict:
            reasons.append("⚠️ IA detectó conflicto con noticias/macroeconómico.")
        return self._finalize(context, best, decision, confidence, reasons, risk_config)

    def _finalize(self, context: dict, best: Any, decision: str, confidence: float, reasons: list[str], risk_config: dict) -> dict:
        if best.rr is not None and best.rr < risk_config["risk"]["min_rr"]:
            decision = Decision.NO_TRADE.value
            reasons.append(f"Bloqueado por riesgo: RR ({best.rr:.2f}) menor a {risk_config['risk']['min_rr']}")
        return self._build_response(context, best, decision, confidence, reasons, risk_config)

    def _build_prompt(self, context: dict, best: Any, memory: list[dict]) -> str:
        f15 = context["features_15m"]
        f1h = context["features_1h"]
        news_context = context.get("news", {})
        texto_memoria = json.dumps(memory, ensure_ascii=False, indent=2) if memory else "Sin historial previo para este setup."
        return f"""
Actúa como evaluador prudente de trading.
Activo: {context['symbol']}
Precio: {context['last_price']}
Tendencia 1H: {f1h.trend}
RSI 15m: {f15.rsi:.2f}
Distancia a VWAP 15m: {f15.distance_to_vwap:.2f}
Patrón 15m: {f15.candle_pattern}
Régimen: {context['regime'].regime}
Estrategia sugerida: {best.strategy_name} ({best.direction})
Razones matemáticas: {', '.join(best.reasons)}
Noticias: {json.dumps(news_context, ensure_ascii=False)}
Memoria: {texto_memoria}
Devuelve JSON válido según el schema.
"""

    def _fallback_reason(self, best: Any, context: dict, memory: list[dict], error: str | None = None):
        news = context.get("news", {}) or {}
        macro_conflict = bool(news.get("block_new_entries")) or news.get("event_risk_level") == "high"
        memory_penalty = any(case.get("decision_tomada") == Decision.NO_TRADE.value for case in memory)

        confidence = min(0.95, max(0.52, best.score / 100))
        if macro_conflict:
            return Decision.NO_TRADE.value, 0.95, "Bloqueado por riesgo macro detectado en el contexto de noticias.", True
        # Si la memoria reciente es mixta, ahora solo forzamos espera cuando la señal
        # todavía no es lo bastante sólida. Antes el castigo era demasiado severo.
        if memory_penalty and best.score < 74:
            return Decision.WAIT_CONFIRMATION.value, max(0.52, confidence - 0.10), "Historial reciente mixto para este setup; conviene esperar una confirmación ligera adicional.", False
        if best.score >= 70 and (best.rr or 0) >= 1.3:
            analysis = "El setup cumple criterios técnicos y riesgo mínimo."
            if error:
                analysis += f" Se usó evaluación local por fallo de IA: {error}"
            return Decision.ENTER_NOW.value, confidence, analysis, False
        if best.score >= 64 and (best.rr or 0) >= 1.2:
            analysis = "La señal es prometedora, pero todavía requiere confirmación adicional."
            if error:
                analysis += f" Se usó evaluación local por fallo de IA: {error}"
            return Decision.WAIT_CONFIRMATION.value, max(0.52, confidence - 0.06), analysis, False
        analysis = "La señal no tiene suficiente calidad todavía para justificar una entrada inmediata."
        if error:
            analysis += f" Se usó evaluación local por fallo de IA: {error}"
        return Decision.NO_TRADE.value, max(0.50, confidence - 0.12), analysis, False

    def _build_response(self, context, best, decision, confidence, reasons, risk_config):
        response = {
            "symbol": context["symbol"],
            "asset_type": context["asset_type"],
            "regime": context["regime"].regime,
            "selected_strategy": best.strategy_name,
            "action": best.direction,
            "confidence": float(confidence),
            "entry": best.entry,
            "stop": best.stop,
            "target_1": best.target_1,
            "target_2": best.target_2,
            "rr": round(best.rr, 2) if best.rr is not None else None,
            "size_pct": risk_config["risk"]["default_size_pct"],
            "reasons": reasons,
            "invalidation": best.invalidation,
            "decision": decision,
        }
        if context.get("asset_type") == "forex":
            response.update(
                {
                    "execution_mode": "manual_cfd_deriv",
                    "execution_platform": os.getenv("DERIV_CFD_PLATFORM", "Deriv MT5 / Deriv cTrader"),
                    "recommended_leverage": os.getenv("DERIV_CFD_RECOMMENDED_LEVERAGE", "1:10"),
                    "max_reference_leverage": os.getenv("DERIV_CFD_MAX_REFERENCE", "1:1000"),
                    "risk_note": "Usar CFD con stop obligatorio y apalancamiento bajo.",
                }
            )
        return response
