"""
OANDA Executor
==============

Este módulo implementa un ejecutor para enviar órdenes de forex a la API REST
de OANDA.  Para utilizarlo es necesario disponer de una cuenta v20 (demo o
real) y un token de API que se obtiene desde el portal de cuentas de OANDA.

**Advertencia**: operar con productos apalancados conlleva un alto riesgo.  El
presente código es un ejemplo educativo y no debe utilizarse para ejecutar
transacciones reales sin el debido conocimiento y autorización.  OpenAI no
asume responsabilidad por su uso.  Consulta siempre la documentación
oficial de OANDA【215930268187465†L65-L83】.

Variables de entorno
--------------------

* ``OANDA_API_URL``: URL base de la API.  Por defecto se usa
  ``https://api-fxpractice.oanda.com`` para cuentas demo.  Para cuentas
  reales sería ``https://api-fxtrade.oanda.com``.
* ``OANDA_API_KEY``: token de acceso personal.  Debe mantenerse en secreto.
* ``OANDA_ACCOUNT_ID``: identificador de la cuenta (número largo).

Uso
---

El ejecutor recibe una señal del motor, determina si debe enviar una
orden de mercado y, en caso afirmativo, realiza una petición POST a
``/v3/accounts/{accountID}/orders`` con los parámetros requeridos por
OANDA.  Actualmente sólo se envían órdenes ``MARKET`` con unidades
determinadas.  Se puede ajustar el número de unidades modificando la
propiedad ``default_units``.

Referencias
-----------

El endpoint para crear una orden se documenta en la página oficial de
OANDA【18370383753189†L221-L244】.  La API requiere autorización mediante
un encabezado ``Authorization: Bearer TOKEN`` y un cuerpo JSON que
especifica el instrumento, las unidades y otros parámetros.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict
from urllib import request, error

from app.utils.enums import Decision


class OandaExecutor:
    """Ejecutor para enviar operaciones forex a OANDA mediante REST.

    Este ejecutor soporta únicamente el tipo de activo ``forex``.  Para otros
    activos delega a otro ejecutor.  La integración básica crea órdenes de
    mercado.  No gestiona stops ni take profits; el monitor global debe
    encargarse de cerrar la posición según corresponda.
    """

    SUPPORTED_ASSETS = {"forex"}

    INSTRUMENT_MAP = {
        "EURUSD=X": "EUR_USD",
        "GBPUSD=X": "GBP_USD",
        "USDJPY=X": "USD_JPY",
        "AUDUSD=X": "AUD_USD",
        "USDCAD=X": "USD_CAD",
        "NZDUSD=X": "NZD_USD",
    }

    def __init__(self) -> None:
        self.api_url = os.getenv("OANDA_API_URL", "https://api-fxpractice.oanda.com")
        self.api_key = os.getenv("OANDA_API_KEY") or ""
        self.account_id = os.getenv("OANDA_ACCOUNT_ID") or ""
        # Número de unidades por defecto para cada operación.  Se puede ajustar
        # según la gestión de riesgo deseada.  Un micro-lote equivale a 1000 unidades.
        try:
            self.default_units = int(os.getenv("OANDA_DEFAULT_UNITS", "1000"))
        except Exception:
            self.default_units = 1000

    def _map_instrument(self, symbol: str) -> str:
        return self.INSTRUMENT_MAP.get(symbol, symbol.replace("=X", "").replace("USD", "_USD"))

    def execute(self, signal: Dict[str, Any]) -> Dict[str, Any]:
        decision = signal.get("decision")
        asset_type = str(signal.get("asset_type", "")).lower()
        if decision != Decision.ENTER_NOW.value:
            return {
                "status": "skipped",
                "message": f"Operación omitida. Decisión: {decision}",
            }
        if asset_type not in self.SUPPORTED_ASSETS:
            return {
                "status": "unsupported",
                "symbol": signal.get("symbol"),
                "asset_type": asset_type,
                "reason": "OandaExecutor sólo gestiona activos forex.",
            }
        # Comprobar credenciales
        if not self.api_key or not self.account_id:
            return {
                "status": "failed",
                "reason": "Faltan API key o account ID para OANDA",
            }
        symbol = signal.get("symbol")
        instrument = self._map_instrument(str(symbol))
        action = str(signal.get("action", "")).lower()
        # Determinar unidades: buy/long -> positivo; sell/short -> negativo
        units = self.default_units
        if action in {"sell", "short", "put"}:
            units = -self.default_units
        elif action in {"buy", "long", "call"}:
            units = self.default_units
        # Construir cuerpo de la orden
        order_body = {
            "order": {
                "units": str(units),
                "instrument": instrument,
                "timeInForce": "FOK",  # Fill or Kill
                "type": "MARKET",
                "positionFill": "DEFAULT",
            }
        }
        data = json.dumps(order_body).encode("utf-8")
        url = f"{self.api_url}/v3/accounts/{self.account_id}/orders"
        req = request.Request(url, data=data, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Authorization", f"Bearer {self.api_key}")
        try:
            with request.urlopen(req) as resp:
                resp_body = resp.read().decode("utf-8")
                # Devolver respuesta simplificada
                return {
                    "status": "entered_oanda",
                    "broker": "oanda",
                    "symbol": symbol,
                    "instrument": instrument,
                    "units": units,
                    "response": json.loads(resp_body),
                }
        except error.HTTPError as e:
            try:
                err_body = e.read().decode("utf-8")
                err_json = json.loads(err_body)
            except Exception:
                err_json = {"error": err_body}
            return {
                "status": "failed",
                "reason": f"Error HTTP {e.code}",
                "details": err_json,
            }
        except Exception as e:
            return {
                "status": "failed",
                "reason": str(e),
            }

    def monitor_open_positions(self) -> Dict[str, Any]:
        """Devuelve una estructura vacía.  La monitorización de posiciones en
        OANDA podría implementarse consultando los endpoints de posiciones y
        trades, pero aquí se deja como ejercicio para el usuario."""
        return {"checked": 0, "closed": [], "open": []}