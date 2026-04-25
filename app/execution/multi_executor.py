"""
MultiExecutor
=============

Este módulo proporciona un contenedor para combinar varios ejecutores
diferentes y enrutar las señales a cada uno según el tipo de activo.
Permite usar un ejecutor para acciones y ETFs (por ejemplo Alpaca) y
otro ejecutor para forex u otros instrumentos.  También consolida
resultados en el monitor de posiciones.

Para utilizarlo se crea una instancia pasando un diccionario con
ejecutores por tipo de activo y un ejecutor por defecto:

.. code-block:: python

    multi_exec = MultiExecutor(
        default_executor=AlpacaPaperExecutor(),
        executors={"forex": ForexDemoExecutor()},
    )

El método ``execute`` enviará la señal al ejecutor correspondiente si
existe.  El método ``monitor_open_positions`` pedirá a cada ejecutor
sus posiciones abiertas y combinará las listas de posiciones abiertas y
cerradas.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


class MultiExecutor:
    """Agrupa varios ejecutores y enruta señales según su tipo de activo."""

    def __init__(self, default_executor: Any, executors: Optional[Dict[str, Any]] = None) -> None:
        self.default_executor = default_executor
        self.executors = executors or {}

    def execute(self, signal: Dict[str, Any]) -> Dict[str, Any]:
        """Envía la señal al ejecutor adecuado basado en asset_type."""

        # ================= SIZE CONTROL GLOBAL =================
        try:
            fixed_size = signal.get("fixed_size_usd", 20.0)

            # Forzar size universal
            signal["size"] = fixed_size
            signal["quantity"] = fixed_size
            signal["qty"] = fixed_size

        except Exception as e:
            signal["size_error"] = str(e)
        # =======================================================

        asset_type = str(signal.get("asset_type", "")).lower()
        executor = self.executors.get(asset_type, self.default_executor)

        try:
            return executor.execute(signal)
        except Exception as e:
            return {"status": "error", "reason": str(e)}

    def monitor_open_positions(self) -> Dict[str, Any]:
        """Combina la monitorización de posiciones de todos los ejecutores."""
        checked_total = 0
        closed_total: List[Any] = []
        open_total: List[Any] = []
        # Incluir ejecutor por defecto y los específicos sin duplicarlos
        processed = set()
        for name, execu in list(self.executors.items()) + [("default", self.default_executor)]:
            if id(execu) in processed:
                continue
            processed.add(id(execu))
            if hasattr(execu, "monitor_open_positions") and callable(getattr(execu, "monitor_open_positions")):
                try:
                    result = execu.monitor_open_positions()
                except Exception:
                    continue
                checked_total += int(result.get("checked", 0) or 0)
                closed_total.extend(result.get("closed", []) or [])
                open_total.extend(result.get("open", []) or [])
        return {"checked": checked_total, "closed": closed_total, "open": open_total}