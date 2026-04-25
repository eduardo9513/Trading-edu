import json
import os
from datetime import datetime, timedelta
from ml_model_pro import train
from app.notifications.telegram import TelegramNotifier
from ml_model_pro import auto_retrain

try:
    from google import genai
    from google.genai import types
except Exception:  # pragma: no cover - optional dependency
    genai = None
    types = None


REAL_STATUSES = {"win", "loss", "breakeven"}


def load_last_week_trades() -> list[dict]:
    trades = []
    cutoff = datetime.now() - timedelta(days=7)
    try:
        with open("trading_logs.jsonl", "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                trade = json.loads(line.strip())
                ts = trade.get("timestamp")
                if ts:
                    try:
                        when = datetime.fromisoformat(ts)
                        if when < cutoff:
                            continue
                    except Exception:
                        pass
                if str(trade.get("execution_result", {}).get("status", "")).lower() in REAL_STATUSES:
                    trades.append(trade)
    except FileNotFoundError:
        print("[!] No se encontró el archivo de logs para auditar.")
    return trades


def calculate_metrics(trades: list[dict]) -> dict:
    total = len(trades)
    if total == 0:
        return {"total_trades": 0, "win_rate": 0, "mensaje": "Sin operaciones cerradas esta semana."}

    wins = sum(1 for t in trades if str(t.get("execution_result", {}).get("status", "")).lower() == "win")
    losses = sum(1 for t in trades if str(t.get("execution_result", {}).get("status", "")).lower() == "loss")
    breakeven = total - wins - losses
    pnl = sum(float(t.get("execution_result", {}).get("pnl", 0.0) or 0.0) for t in trades)
    rr_sum = sum(float(t.get("execution_result", {}).get("rr_real", 0.0) or 0.0) for t in trades)
    return {
        "total_trades": total,
        "win_rate": round(wins / total, 4),
        "wins": wins,
        "losses": losses,
        "breakeven": breakeven,
        "net_pnl": round(pnl, 4),
        "avg_rr": round(rr_sum / total, 4),
    }


def run_weekly_review():
    print(f"\n[📊] Iniciando auditoría semanal: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    trades = load_last_week_trades()
    metrics = calculate_metrics(trades)
    if metrics["total_trades"] == 0:
        print("[📊] Nada que auditar esta semana.")
        return

    review = _generate_review(metrics)
    with open("weekly_review.json", "w", encoding="utf-8") as f:
        json.dump(review, f, ensure_ascii=False, indent=2)

    notifier = TelegramNotifier()
    notifier.send(
        {
            "symbol": "AUDITORÍA SEMANAL",
            "decision": "REPORT",
            "reasons": [
                f"Tasa de acierto real: {metrics['win_rate'] * 100:.1f}% ({metrics['total_trades']} trades cerrados)",
                f"Wins/Losses/BE: {metrics['wins']}/{metrics['losses']}/{metrics['breakeven']}",
                f"PnL neto: {metrics['net_pnl']:.2f} | RR promedio: {metrics['avg_rr']:.2f}",
                f"Resumen: {review['summary']}",
                f"Enfoque próxima semana: {review['next_week_focus']}",
            ],
        }
    )
    print("[📊] Auditoría finalizada y enviada por Telegram.")


def _generate_review(metrics: dict) -> dict:
    api_key = os.getenv("GEMINI_API_KEY")
    if api_key and genai is not None and types is not None:
        try:
            client = genai.Client(api_key=api_key)
            schema = {
                "type": "object",
                "properties": {
                    "summary": {"type": "string"},
                    "main_failures": {"type": "array", "items": {"type": "string"}},
                    "suggested_improvements": {"type": "array", "items": {"type": "string"}},
                    "next_week_focus": {"type": "string"},
                },
                "required": ["summary", "main_failures", "suggested_improvements", "next_week_focus"],
            }
            prompt = "Analiza estas métricas semanales reales y responde JSON válido. " + json.dumps(metrics, ensure_ascii=False)
            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_json_schema=schema,
                    temperature=0.2,
                ),
            )
            return json.loads(response.text)
        except Exception:
            pass

    win_rate = metrics["win_rate"] * 100
    if win_rate >= 60:
        summary = "Semana sólida: los trades cerrados mantuvieron ventaja estadística real."
        focus = "Mantener disciplina y aumentar solo setups con RR real positivo consistente."
    else:
        summary = "Semana débil: los resultados cerrados exigen filtros más estrictos antes de entrar."
        focus = "Reducir tamaño, elevar confirmaciones y revisar activos/horarios con peor desempeño."
    return {
        "summary": summary,
        "main_failures": ["Muestra limitada o mezcla de setups", "Algunos contextos siguen sin suficiente confirmación"],
        "suggested_improvements": ["Elevar filtros en activos/horas flojas", "Mantener seguimiento de RR real y PnL por estrategia"],
        "next_week_focus": focus,
    }

def retrain_if_needed(trades_count):
    if trades_count > 200:
        print("Reentrenando modelo PRO...")
        train()

def weekly_review():
    auto_retrain()