import json
from datetime import datetime

import pytz

from app.notifications.telegram import TelegramNotifier


REAL_STATUSES = {"win", "loss", "breakeven"}


def run_daily_review():
    print("\n[📊] Ejecutando Evaluación de Cierre de Mercado...")

    ny_tz = pytz.timezone("America/New_York")
    today_str = datetime.now(ny_tz).strftime("%Y-%m-%d")
    operaciones_hoy = []

    try:
        with open("trading_logs.jsonl", "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                trade = json.loads(line)
                if not trade.get("timestamp", "").startswith(today_str):
                    continue
                if trade.get("decision") != "enter_now":
                    continue
                if str(trade.get("execution_result", {}).get("status", "")).lower() not in REAL_STATUSES:
                    continue
                operaciones_hoy.append(trade)
    except FileNotFoundError:
        print(" [!] No hay archivo de logs para evaluar.")
        return

    notifier = TelegramNotifier()
    if not operaciones_hoy:
        notifier.send({
            "symbol": "CIERRE DIARIO",
            "decision": "REPORT",
            "reasons": ["Hoy no hubo operaciones cerradas con resultado real en el log."],
        })
        return

    resumen = []
    wins = 0
    losses = 0
    breakeven = 0
    pnl_total = 0.0

    for trade in operaciones_hoy:
        sym = trade["symbol"]
        raw = trade.get("raw_signal", {})
        result = trade.get("execution_result", {})
        action = raw.get("action", "")
        entry = raw.get("entry")
        exit_price = result.get("exit_price")
        status = str(result.get("status", "")).lower()
        reason = result.get("exit_reason", "n/a")
        pnl = float(result.get("pnl", 0.0) or 0.0)
        rr_real = float(result.get("rr_real", 0.0) or 0.0)
        pnl_total += pnl

        if status == "win":
            wins += 1
            emoji = "✅"
        elif status == "loss":
            losses += 1
            emoji = "❌"
        else:
            breakeven += 1
            emoji = "⚪"

        resumen.append(
            f"• {sym} ({action}): entrada {entry} -> salida {exit_price} | {emoji} {status.upper()} | PnL {pnl:.2f} | RR {rr_real:.2f} | {reason}"
        )

    mensaje_final = [
        f"🏁 Cierre diario real: {wins} ganadoras | {losses} perdedoras | {breakeven} BE",
        f"💵 PnL neto del día: {pnl_total:.2f}",
        "",
    ] + resumen

    notifier.send({
        "symbol": "CIERRE DIARIO",
        "decision": "REPORT",
        "reasons": mensaje_final,
    })
    print(" [📊] Reporte de cierre enviado a Telegram.")
