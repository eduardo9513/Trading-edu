import os
import requests
from dotenv import load_dotenv

# 1. Cargamos tu archivo .env
load_dotenv()
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")  # Revisa que así se llame tu variable en el .env
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")  # Revisa que así se llame tu variable en el .env

print("--- DIAGNÓSTICO DE TELEGRAM ---")
print(f"Token detectado: {str(TOKEN)[:5]}... (oculto por seguridad)")
print(f"Chat ID detectado: {CHAT_ID}")

if not TOKEN or not CHAT_ID:
    print("❌ ERROR: Faltan el Token o el Chat ID en tu archivo .env")
else:
    # 2. Intentamos enviar un mensaje simple
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": "🤖 ¡Prueba directa exitosa! Tu bot se puede comunicar."
    }
    
    print("Enviando mensaje...")
    respuesta = requests.post(url, json=payload)
    
    # 3. Imprimimos lo que responda Telegram
    print(f"Respuesta del servidor: {respuesta.status_code}")
    print(f"Detalle: {respuesta.text}")