import os
from datetime import datetime

import requests
from dotenv import load_dotenv


class TelegramNotifier:
    def __init__(self):
        load_dotenv()
        self.bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
        self.chat_id = os.getenv("TELEGRAM_CHAT_ID")

    def send(self, signal: dict):
        if signal.get("decision") == "REPORT":
            msg = "\n".join(signal.get("reasons", []))
            self._send_text(f"📊 {signal.get('symbol', 'REPORTE')}\n{'-' * 20}\n{msg}")
            return

        if signal.get("decision") == "no_trade":
            return

        message = self._format_message(signal)
        self._send_text(message)

    def _format_message(self, signal: dict) -> str:
        asset_type = signal.get("asset_type", "unknown").upper()
        symbol = signal.get("symbol", "UNKNOWN")
        strategy = signal.get("selected_strategy", "N/A")
        decision = signal.get("decision", "WAIT_CONFIRMATION").replace("_", " ").upper()
        confidence = int(float(signal.get("confidence", 0)) * 100)

        action_raw = str(signal.get("action", "")).lower()
        direction = action_raw.upper()
        if asset_type == "FOREX":
            if "buy" in action_raw or "long" in action_raw:
                direction = "LONG 🟢"
            elif "sell" in action_raw or "short" in action_raw:
                direction = "SHORT 🔴"
        elif asset_type in ["ETF", "STOCK", "COMMODITY"]:
            if "call" in action_raw:
                direction = "BUY CALL 📈"
            elif "put" in action_raw:
                direction = "BUY PUT 📉"
            elif "buy" in action_raw or "long" in action_raw:
                direction = "BUY 🟢"
            elif "sell" in action_raw or "short" in action_raw:
                direction = "SELL 🔴"

        reasons = signal.get("reasons", [])
        ai_summary = "Análisis técnico validado por IA."
        tech_reasons = []
        macro_conflict = "Bajo"
        for r in reasons:
            if "🗣️ Opinión IA:" in r:
                ai_summary = r.replace("🗣️ Opinión IA:", "").strip()
            elif "⚠️ IA detectó conflicto" in r:
                macro_conflict = "ALTO ⚠️"
            else:
                tech_reasons.append(f"• {r}")

        tech_reasons_str = "\n".join(tech_reasons) if tech_reasons else "• Señal algorítmica"
        invalidation = signal.get("invalidation", "Pérdida de estructura técnica")
        if isinstance(invalidation, list):
            invalidation = "\n".join(f"• {item}" for item in invalidation)
        signal_id = f"{asset_type[:2]}-{symbol}-{datetime.now().strftime('%Y%m%d-%H%M')}"

        msg = f"🔔 ALERTA DE TRADING | {asset_type}\n"
        msg += f"Activo: #{symbol}\n"
        msg += f"Dirección: {direction}\n"
        msg += f"Setup: {strategy}\n"
        msg += f"Estado: <b>{decision}</b>\n"
        msg += f"ID: {signal_id}\n\n"
        msg += f"🌐 <b>Contexto</b>\n"
        msg += f"• Régimen: {str(signal.get('regime', 'N/A')).replace('_', ' ').title()}\n\n"
        msg += f"🎯 <b>Niveles</b>\n"
        msg += f"• Entrada: {signal.get('entry', 0)}\n"
        msg += f"• Stop: {signal.get('stop', 0)}\n"
        msg += f"• TP1: {signal.get('target_1', 0)}\n"
        msg += f"• TP2: {signal.get('target_2', 0)}\n"
        msg += f"• R:R: {signal.get('rr', 0)}\n\n"
        msg += f"⚠️ <b>Riesgo</b>\n"
        msg += f"• Confianza IA: {confidence}%\n"
        msg += f"• Riesgo Macro: {macro_conflict}\n"
        msg += f"• Tamaño cuenta: {signal.get('size_pct', 0)}%\n\n"
        if asset_type == "FOREX":
            msg += f"📉 <b>CFD Forex</b>\n"
            msg += f"• Plataforma: {signal.get('execution_platform', 'Deriv MT5 / Deriv cTrader')}\n"
            msg += f"• Modo: {signal.get('execution_mode', 'manual_cfd_deriv')}\n"
            msg += f"• Apalancamiento sugerido: {signal.get('recommended_leverage', '1:10')}\n"
            msg += f"• Referencia máxima plataforma: {signal.get('max_reference_leverage', '1:1000')}\n"
            msg += f"• Nota: {signal.get('risk_note', 'Usar stop obligatorio.')}\n\n"
        msg += f"✅ <b>Confirmaciones Técnicas</b>\n{tech_reasons_str}\n\n"
        msg += f"❌ <b>Invalida si</b>\n{invalidation}\n\n"
        msg += f"🧠 <b>Resumen IA</b>\n{ai_summary}"
        return msg

    def _send_text(self, text: str):
        if not self.bot_token or not self.chat_id:
            print("\n" + "=" * 50)
            print("📩 NOTIFICACIÓN TELEGRAM (simulada por falta de credenciales)")
            print("-" * 50)
            print(text.replace("<b>", "").replace("</b>", ""))
            print("=" * 50 + "\n")
            return

        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        payload = {"chat_id": self.chat_id, "text": text, "parse_mode": "HTML"}
        try:
            response = requests.post(url, json=payload, timeout=15)
            response.raise_for_status()
            data = response.json()
            if not data.get("ok", False):
                raise RuntimeError(f"Telegram respondió con error: {data}")
            print(" [📲] Alerta enviada a Telegram.")
        except Exception as e:
            print(f" [X] Error enviando a Telegram: {e}")

    def send_trade_closed(self, trade: dict):
        """Envía una notificación cuando se cierra una operación.

        Args:
            trade: Diccionario con la información de la operación cerrada. Se
                espera que contenga al menos los campos: symbol, asset_type,
                status, exit_reason, pnl, pnl_pct, rr_real, entry_price,
                exit_price, stop, target_1, target_2 y timestamps.

        """
        symbol = trade.get("symbol", "-")
        asset_type = str(trade.get("asset_type", "")).upper()
        status = trade.get("status", "-")
        reason = trade.get("exit_reason", "-")
        pnl = trade.get("pnl", 0.0)
        pnl_pct = trade.get("pnl_pct", 0.0)
        rr_real = trade.get("rr_real", 0.0)
        entry_price = trade.get("entry_price") or trade.get("entry")
        exit_price = trade.get("exit_price") or trade.get("exit")
        stop = trade.get("stop") or trade.get("stop_price")
        target1 = trade.get("target_1") or trade.get("target1")
        target2 = trade.get("target_2") or trade.get("target2")
        strategy = trade.get("strategy") or trade.get("selected_strategy", "N/A")
        entry_time = trade.get("entry_time") or trade.get("open_time")
        exit_time = trade.get("exit_time") or trade.get("close_time")

        msg = f"🏁 CIERRE DE OPERACIÓN | {asset_type}\n"
        msg += f"Activo: #{symbol}\n"
        msg += f"Dirección: {trade.get('position_side', '').upper()}\n"
        msg += f"Setup: {strategy}\n"
        msg += f"Resultado: <b>{status.upper()}</b>\n"
        msg += f"Motivo cierre: {reason}\n"
        msg += f"Entrada: {entry_price} | Salida: {exit_price}\n"
        if stop is not None:
            msg += f"Stop: {stop} | TP1: {target1} | TP2: {target2}\n"
        msg += f"PnL: {pnl} ({pnl_pct}%) | RR real: {rr_real}\n"
        if entry_time:
            msg += f"Abierta: {entry_time}\n"
        if exit_time:
            msg += f"Cerrada: {exit_time}\n"
        self._send_text(msg)
