"""
Forex Demo Executor
===================

Este módulo proporciona un ejecutor de demostración para señales de forex.
Su objetivo es permitir que el sistema genere y registre entradas de divisas
cuando Alpaca u otro broker en vivo no soporta esos instrumentos.  La
ejecución se simula y no se envían órdenes reales; sin embargo, se devuelve
un resultado coherente que puede ser procesado por el monitor de
posiciones.

Esta clase implementa una interfaz mínima similar a la del `AlpacaPaperExecutor`:

* `execute(signal) -> dict`: recibe una señal y, si la decisión es
  ``enter_now`` y el tipo de activo es ``forex``, devuelve un diccionario con
  estado ``entered_demo`` y una entrada simulada.  Si la decisión no es
  entrar, devuelve un estado ``skipped``.

* `monitor_open_positions() -> dict`: devuelve un diccionario con listas
  vacías, ya que este ejecutor no mantiene posiciones abiertas (todo es
  simulado).

Al registrar las simulaciones, se incluye la clave ``broker`` con el
valor ``forex_demo`` para que el registro identifique claramente el
origen de la operación.

Esta implementación no gestiona stops, targets ni trailing; se asume que
el monitor global se encargará de cerrar la posición basándose en datos
futuros del proveedor de mercado.
"""

from __future__ import annotations

from typing import Any, Dict

from app.utils.enums import Decision


class ForexDemoExecutor:
    """Ejecutor de demostración para operar pares de divisas en modo simulado."""

    SUPPORTED_ASSETS = {"forex"}

    def __init__(self) -> None:
        # No hay estado persistente para el demo
        self.open_trades: Dict[str, Any] = {}

    def execute(self, signal: Dict[str, Any]) -> Dict[str, Any]:
        """
        Ejecuta una señal de forex de forma simulada.

        Parameters
        ----------
        signal : dict
            Señal generada por el motor.  Debe contener las claves
            ``decision`` y ``asset_type``.

        Returns
        -------
        dict
            Resultado de la ejecución.  Devuelve ``entered_demo`` cuando se
            genera una entrada simulada, ``skipped`` si no se ejecuta.
        """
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
                "reason": "El ejecutor ForexDemo sólo soporta divisas.",
            }
        # Generamos una entrada simulada básica; el monitor se encargará de
        # cerrar la posición más adelante si corresponde.
        return {
            "status": "entered_demo",
            "broker": "forex_demo",
            "symbol": signal.get("symbol"),
            "side": signal.get("action"),
            "position_side": signal.get("action"),
            "qty": 1,
            "entry_price": signal.get("entry"),
            "message": "Entrada simulada en forex. No se envía orden real.",
        }

    def monitor_open_positions(self) -> Dict[str, Any]:
        """No hay posiciones a monitorizar en el modo demo."""
        return {"checked": 0, "closed": [], "open": []}