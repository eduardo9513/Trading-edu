import os
from dotenv import load_dotenv
from app.notifications.telegram import TelegramNotifier

# 1. Cargamos las credenciales
load_dotenv()
token = os.getenv("TELEGRAM_BOT_TOKEN")
chat_id = os.getenv("TELEGRAM_CHAT_ID")

print(f"Buscando credenciales...")
print(f"Token encontrado: {'Sí' if token else 'No'}")
print(f"Chat ID encontrado: {'Sí' if chat_id else 'No'}\n")

# 2. Intentamos enviar un mensaje
print("Enviando mensaje de prueba a Telegram...")
notifier = TelegramNotifier()
notifier.send({
    "decision": "REPORT",
    "symbol": "PRUEBA DE CONEXIÓN",
    "reasons": ["Hola Julio, si estás leyendo esto, la conexión de tu bot con Telegram funciona a la perfección. 🚀"]
})
print("Proceso terminado. ¡Revisa tu celular!")