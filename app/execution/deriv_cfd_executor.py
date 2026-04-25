"""
Deriv CFD executor (manual-ready)

Deriv offers CFD trading through Deriv MT5 and Deriv cTrader, but its public
MT5 APIs are for account management rather than direct trade execution. This
executor therefore prepares forex CFD orders for manual or semi-manual
execution on Deriv's CFD platforms. It keeps the system honest: the alert is
fully adapted to CFDs, but the execution result is labelled as manual-ready
instead of pretending that an unsupported API order was placed.
"""

from __future__ import annotations

import os
from typing import Any, Dict

from app.utils.enums import Decision


class DerivCFDExecutor:
    SUPPORTED_ASSETS = {"forex"}

    SYMBOL_MAP = {
        "EURUSD=X": "EURUSD",
        "GBPUSD=X": "GBPUSD",
        "USDJPY=X": "USDJPY",
        "AUDUSD=X": "AUDUSD",
        "USDCAD=X": "USDCAD",
        "NZDUSD=X": "NZDUSD",
    }

    def __init__(self) -> None:
        self.platform = os.getenv("DERIV_CFD_PLATFORM", "Deriv MT5 / Deriv cTrader")
        self.recommended_leverage = os.getenv("DERIV_CFD_RECOMMENDED_LEVERAGE", "1:10")
        self.max_reference_leverage = os.getenv("DERIV_CFD_MAX_REFERENCE", "1:1000")

    def _map_symbol(self, symbol: str) -> str:
        return self.SYMBOL_MAP.get(symbol, symbol.replace("=X", ""))

    def execute(self, signal: Dict[str, Any]) -> Dict[str, Any]:
        decision = signal.get("decision")
        asset_type = str(signal.get("asset_type", "")).lower()
        if decision != Decision.ENTER_NOW.value:
            return {"status": "skipped", "message": f"Operación omitida. Decisión: {decision}"}
        if asset_type not in self.SUPPORTED_ASSETS:
            return {
                "status": "unsupported",
                "asset_type": asset_type,
                "reason": "DerivCFDExecutor sólo prepara operaciones de forex CFD.",
            }

        symbol = str(signal.get("symbol", ""))
        cfd_symbol = self._map_symbol(symbol)
        action = str(signal.get("action", "")).lower()
        side = "LONG" if action in {"buy", "long"} else "SHORT"
        return {
            "status": "manual_ready_cfd",
            "broker": "deriv_cfd",
            "platform": self.platform,
            "symbol": symbol,
            "cfd_symbol": cfd_symbol,
            "side": side,
            "entry_price": signal.get("entry"),
            "stop": signal.get("stop"),
            "target_1": signal.get("target_1"),
            "target_2": signal.get("target_2"),
            "recommended_leverage": signal.get("recommended_leverage", self.recommended_leverage),
            "max_reference_leverage": signal.get("max_reference_leverage", self.max_reference_leverage),
            "message": (
                f"Señal CFD lista para ejecutar manualmente en {self.platform}. "
                f"Abrir {side} en {cfd_symbol} con el stop/TP sugeridos."
            ),
        }

    def monitor_open_positions(self) -> Dict[str, Any]:
        return {"checked": 0, "closed": [], "open": []}
