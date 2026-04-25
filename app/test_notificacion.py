from app.notifications.telegram import TelegramNotifier

# 1. Iniciamos tu notificador
notifier = TelegramNotifier()

# 2. Fabricamos la señal completa (como si saliera del Orquestador y de Gemini)
senal_prueba = {
    "symbol": "AAPL",
    "asset_type": "stock",
    "decision": "enter_now",
    "confidence": 0.92,
    "risk_note": "Riesgo macroeconómico bajo. Todo despejado.",
    "reasons": [
        "El precio rompió la EMA40 con fuerza.",
        "Volumen relativo superior a 1.5x en la temporalidad de 15m.",
        "IA (Gemini): El patrón de velas indica continuación alcista clara."
    ],
    "execution_result": {
        "status": "executed",
        "broker": "alpaca_paper",
        "order_id": "8ee018d6-9ae6-4cbc-b2b6-c0a813973f6a",
        "price": "market"
    }
}

# 3. ¡Disparamos el mensaje a tu celular!
print("Enviando notificación a Telegram...")
notifier.send(senal_prueba)
print("¡Revisa tu Telegram!")