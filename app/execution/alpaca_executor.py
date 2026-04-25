import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from dotenv import load_dotenv

try:
    from alpaca.trading.client import TradingClient
    from alpaca.trading.requests import MarketOrderRequest
    from alpaca.trading.enums import OrderSide, TimeInForce
except Exception:  # pragma: no cover - optional dependency
    TradingClient = None
    MarketOrderRequest = None
    OrderSide = None
    TimeInForce = None

from app.utils.enums import Decision


class AlpacaPaperExecutor:
    """
    Ejecuta entradas en Alpaca Paper y mantiene un estado local de posiciones
    abiertas para poder monitorearlas y cerrarlas automáticamente.
    """

    SUPPORTED_ASSETS = {"stock", "etf"}

    # Flag de clase para evitar imprimir repetidamente el mensaje de conexión
    _printed_connect_msg = False

    def __init__(
        self,
        state_filepath: str = "alpaca_live_state.json",
        closed_trades_filepath: str = "alpaca_closed_trades.jsonl",
    ):
        load_dotenv()
        self.api_key = os.getenv("ALPACA_API_KEY")
        self.secret_key = os.getenv("ALPACA_SECRET_KEY")
        self.api: Optional[Any] = None
        self.state_filepath = Path(state_filepath)
        self.closed_trades_filepath = Path(closed_trades_filepath)
        self.max_holding_minutes = int(os.getenv("ALPACA_MAX_HOLD_MINUTES", "390"))
        self.default_qty = max(1, int(os.getenv("ALPACA_DEFAULT_QTY", "1") or 1))

        self.state = self._load_state()

        if TradingClient is None:
            print(" [!] alpaca-py no está instalado. Se activará modo simulación local.")
            return
        if not self.api_key or not self.secret_key:
            print(" [!] Faltan credenciales de Alpaca. Se activará modo simulación local.")
            return

        try:
            self.api = TradingClient(self.api_key, self.secret_key, paper=True)
            account = self.api.get_account()
            # Mostrar mensaje de conexión solo la primera vez para evitar spam
            if not AlpacaPaperExecutor._printed_connect_msg:
                print(f" [🏦] Conectado a Alpaca Paper Trading. Buying power: ${account.buying_power}")
                AlpacaPaperExecutor._printed_connect_msg = True
        except Exception as e:
            print(f" [!] No se pudo conectar a Alpaca. Se activará modo simulación local: {e}")
            self.api = None

    def execute(self, signal: dict) -> dict:
        decision = signal.get("decision")
        if decision != Decision.ENTER_NOW.value:
            return {"status": "skipped", "message": f"Operación omitida. Decisión: {decision}"}

        asset_type = str(signal.get("asset_type", "")).lower()
        symbol = self._normalize_broker_symbol(signal.get("symbol"), asset_type)
        if asset_type not in self.SUPPORTED_ASSETS:
            return {
                "status": "unsupported",
                "symbol": symbol,
                "asset_type": asset_type,
                "reason": "El ejecutor Alpaca en vivo quedó preparado para stocks y ETFs. Forex y commodities siguen siendo solo de análisis/replay.",
            }

        if not symbol:
            return {"status": "failed", "reason": "Símbolo inválido"}
        if symbol in self.state.get("open_trades", {}):
            return {
                "status": "skipped",
                "symbol": symbol,
                "reason": "Ya existe una posición abierta rastreada para este símbolo.",
            }

        broker_side, position_side = self._map_action(signal.get("action"))
        if broker_side is None or position_side is None:
            return {"status": "failed", "reason": f"Acción no soportada: {signal.get('action')}"}

        qty = self._resolve_qty(signal)
        if qty <= 0:
            return {"status": "failed", "reason": "Cantidad inválida"}

        if self.api is None or MarketOrderRequest is None:
            entry_price = self._safe_float(signal.get("entry"))
            open_trade = self._build_open_trade(
                signal=signal,
                symbol=symbol,
                qty=qty,
                broker_side=broker_side,
                position_side=position_side,
                order_id=f"offline-{int(time.time())}",
                entry_price=entry_price,
                broker_status="simulated",
            )
            self.state.setdefault("open_trades", {})[symbol] = open_trade
            self._save_state()
            return {
                "status": "entered_simulated",
                "broker": "alpaca_paper_offline",
                "symbol": symbol,
                "side": broker_side,
                "position_side": position_side,
                "qty": qty,
                "entry_price": entry_price,
                "message": "Entrada simulada registrada localmente. El monitoreo puede cerrarla con precios provistos manualmente.",
            }

        try:
            order = self.api.submit_order(
                order_data=MarketOrderRequest(
                    symbol=symbol,
                    qty=qty,
                    side=OrderSide.BUY if broker_side == "buy" else OrderSide.SELL,
                    time_in_force=TimeInForce.DAY,
                )
            )
            fill = self._await_order_fill(getattr(order, "id", None))
            entry_price = fill["filled_avg_price"] or self._safe_float(signal.get("entry"))
            open_trade = self._build_open_trade(
                signal=signal,
                symbol=symbol,
                qty=qty,
                broker_side=broker_side,
                position_side=position_side,
                order_id=str(getattr(order, "id", "")),
                entry_price=entry_price,
                broker_status=fill["status"],
            )
            open_trade["entry_filled_qty"] = fill["filled_qty"]
            self.state.setdefault("open_trades", {})[symbol] = open_trade
            self._save_state()
            return {
                "status": "entered",
                "broker": "alpaca_paper",
                "order_id": open_trade["entry_order_id"],
                "symbol": symbol,
                "side": broker_side,
                "position_side": position_side,
                "qty": qty,
                "entry_price": entry_price,
                "broker_order_status": fill["status"],
            }
        except Exception as e:
            return {"status": "failed", "reason": str(e), "symbol": symbol, "qty": qty}

    def get_account_state(self) -> dict:
        open_positions = len(self.state.get("open_trades", {}))
        daily_loss_pct = 0.0

        equity = None
        if self.api is not None:
            try:
                account = self.api.get_account()
                equity = self._safe_float(getattr(account, "equity", None))
                broker_positions = self._safe_len(self.api.get_all_positions())
                open_positions = max(open_positions, broker_positions)
            except Exception:
                pass

        today = datetime.now(timezone.utc).date().isoformat()
        today_pnl = 0.0
        if self.closed_trades_filepath.exists():
            try:
                with self.closed_trades_filepath.open("r", encoding="utf-8") as f:
                    for line in f:
                        if not line.strip():
                            continue
                        row = json.loads(line)
                        exit_time = str(row.get("exit_time", ""))
                        if exit_time.startswith(today):
                            today_pnl += self._safe_float(row.get("pnl"))
            except Exception:
                pass

        if equity and today_pnl < 0:
            daily_loss_pct = abs(today_pnl) / equity * 100.0

        return {
            "open_positions": int(open_positions),
            "daily_loss_pct": round(float(daily_loss_pct), 6),
            "closed_pnl_today": round(float(today_pnl), 6),
        }

    def monitor_open_positions(self, current_prices: dict | None = None) -> dict:
        open_trades = dict(self.state.get("open_trades", {}))
        if not open_trades:
            return {"checked": 0, "closed": [], "open": []}

        current_prices = current_prices or {}
        broker_positions = self._fetch_broker_positions() if self.api is not None else {}
        closed = []
        still_open = []

        for symbol, trade in open_trades.items():
            broker_pos = broker_positions.get(symbol)
            if self.api is not None and broker_pos is None:
                closed_trade = self._reconcile_missing_broker_position(trade)
                closed.append(closed_trade)
                continue

            latest_price = self._safe_float(current_prices.get(symbol))
            if latest_price <= 0 and broker_pos is not None:
                latest_price = self._safe_float(broker_pos.get("current_price"))

            exit_reason = None
            if latest_price > 0:
                if self._hit_target(trade["position_side"], latest_price, self._safe_float(trade.get("target_1"))):
                    exit_reason = "target_hit"
                elif self._hit_stop(trade["position_side"], latest_price, self._safe_float(trade.get("stop"))):
                    exit_reason = "stop_hit"

            if exit_reason is None and self._is_time_exit_due(trade):
                exit_reason = "time_exit"

            if exit_reason is None:
                still_open.append({
                    "symbol": symbol,
                    "position_side": trade.get("position_side"),
                    "entry_price": trade.get("entry_price"),
                    "stop": trade.get("stop"),
                    "target_1": trade.get("target_1"),
                    "current_price": latest_price if latest_price > 0 else None,
                })
                continue

            closed_trade = self.close_position(symbol, reason=exit_reason, market_price=latest_price if latest_price > 0 else None)
            closed.append(closed_trade)

        return {"checked": len(open_trades), "closed": closed, "open": still_open}

    def close_position(self, symbol: str, reason: str, market_price: float | None = None) -> dict:
        trade = self.state.get("open_trades", {}).get(symbol)
        if not trade:
            return {"status": "failed", "symbol": symbol, "reason": "Posición no encontrada en el estado local."}

        exit_price = self._safe_float(market_price)
        broker_status = "simulated"
        exit_order_id = None
        reconciled = False

        if reason == "position_missing_on_broker":
            exit_price = exit_price or self._safe_float(trade.get("entry_price"))
            broker_status = "missing_on_broker"
            reconciled = False
        elif self.api is not None and MarketOrderRequest is not None:
            try:
                broker_side = "sell" if trade.get("position_side") == "long" else "buy"
                qty = abs(int(float(trade.get("qty", 0) or 0)))
                order = self.api.submit_order(
                    order_data=MarketOrderRequest(
                        symbol=symbol,
                        qty=qty,
                        side=OrderSide.BUY if broker_side == "buy" else OrderSide.SELL,
                        time_in_force=TimeInForce.DAY,
                    )
                )
                exit_order_id = str(getattr(order, "id", ""))
                fill = self._await_order_fill(getattr(order, "id", None))
                exit_price = fill["filled_avg_price"] or exit_price or self._safe_float(trade.get("entry_price"))
                broker_status = fill["status"]
                reconciled = True
            except Exception as e:
                broker_status = f"close_error:{e}"
                exit_price = exit_price or self._safe_float(trade.get("entry_price"))
        else:
            exit_price = exit_price or self._safe_float(trade.get("entry_price"))
            broker_status = "simulated_close"
            reconciled = False

        entry_price = self._safe_float(trade.get("entry_price"))
        stop = self._safe_float(trade.get("stop"))
        risk_per_share = abs(entry_price - stop)
        pnl = self._pnl(trade.get("position_side"), entry_price, exit_price)
        pnl_pct = (pnl / entry_price * 100.0) if entry_price else 0.0
        rr_real = (pnl / risk_per_share) if risk_per_share else 0.0
        status = self._classify_result(reason, pnl)

        closed_trade = {
            "status": status,
            "symbol": symbol,
            "asset_type": trade.get("asset_type"),
            "strategy": trade.get("strategy"),
            "action": trade.get("action"),
            "position_side": trade.get("position_side"),
            "qty": trade.get("qty"),
            "entry_price": round(entry_price, 6),
            "exit_price": round(exit_price, 6),
            "entry_time": trade.get("entry_time"),
            "exit_time": datetime.now(timezone.utc).isoformat(),
            "entry_order_id": trade.get("entry_order_id"),
            "exit_order_id": exit_order_id,
            "stop": trade.get("stop"),
            "target_1": trade.get("target_1"),
            "target_2": trade.get("target_2"),
            "exit_reason": reason,
            "pnl": round(pnl, 6),
            "pnl_pct": round(pnl_pct, 6),
            "rr_real": round(rr_real, 6),
            "target_reached": reason == "target_hit",
            "stop_reached": reason == "stop_hit",
            "broker_status": broker_status,
            "broker_reconciled": reconciled,
            "signal_snapshot": trade.get("signal_snapshot", {}),
        }

        self.state.setdefault("open_trades", {}).pop(symbol, None)
        self._save_state()
        self._append_closed_trade(closed_trade)
        return closed_trade

    def _build_open_trade(
        self,
        signal: dict,
        symbol: str,
        qty: int,
        broker_side: str,
        position_side: str,
        order_id: str,
        entry_price: float,
        broker_status: str,
    ) -> dict:
        return {
            "symbol": symbol,
            "asset_type": signal.get("asset_type"),
            "strategy": signal.get("selected_strategy"),
            "action": signal.get("action"),
            "position_side": position_side,
            "broker_side": broker_side,
            "qty": qty,
            "entry_price": round(self._safe_float(entry_price), 6),
            "stop": self._safe_float(signal.get("stop")),
            "target_1": self._safe_float(signal.get("target_1")),
            "target_2": self._safe_float(signal.get("target_2")),
            "rr_expected": self._safe_float(signal.get("rr")),
            "entry_order_id": order_id,
            "entry_time": datetime.now(timezone.utc).isoformat(),
            "entry_broker_status": broker_status,
            "signal_snapshot": {
                "symbol": signal.get("symbol"),
                "asset_type": signal.get("asset_type"),
                "selected_strategy": signal.get("selected_strategy"),
                "action": signal.get("action"),
                "decision": signal.get("decision"),
                "entry": signal.get("entry"),
                "stop": signal.get("stop"),
                "target_1": signal.get("target_1"),
                "target_2": signal.get("target_2"),
                "rr": signal.get("rr"),
                "size_pct": signal.get("size_pct"),
                "confidence": signal.get("confidence"),
                "regime": signal.get("regime"),
            },
        }

    def _await_order_fill(self, order_id: Any, timeout_seconds: int = 25, poll_seconds: float = 1.0) -> dict:
        if self.api is None or order_id is None or not hasattr(self.api, "get_order_by_id"):
            return {"status": "unknown", "filled_avg_price": 0.0, "filled_qty": 0.0}

        deadline = time.time() + timeout_seconds
        last_status = "unknown"
        last_price = 0.0
        last_qty = 0.0
        while time.time() <= deadline:
            try:
                order = self.api.get_order_by_id(order_id)
                last_status = str(getattr(order, "status", "unknown")).lower()
                last_price = self._safe_float(getattr(order, "filled_avg_price", None), default=last_price)
                last_qty = self._safe_float(getattr(order, "filled_qty", None), default=last_qty)
                if last_status in {"filled", "canceled", "rejected", "expired"}:
                    break
            except Exception:
                pass
            time.sleep(poll_seconds)
        return {"status": last_status, "filled_avg_price": last_price, "filled_qty": last_qty}

    def _fetch_broker_positions(self) -> dict:
        positions_map = {}
        if self.api is None or not hasattr(self.api, "get_all_positions"):
            return positions_map
        try:
            positions = self.api.get_all_positions()
            for position in positions:
                symbol = str(getattr(position, "symbol", "")).upper()
                qty = self._safe_float(getattr(position, "qty", None))
                positions_map[symbol] = {
                    "qty": qty,
                    "current_price": self._safe_float(getattr(position, "current_price", None)),
                    "side": "long" if qty >= 0 else "short",
                }
        except Exception:
            pass
        return positions_map

    def _reconcile_missing_broker_position(self, trade: dict) -> dict:
        symbol = trade.get("symbol")
        return self.close_position(symbol, reason="position_missing_on_broker", market_price=self._safe_float(trade.get("entry_price")))

    def _append_closed_trade(self, closed_trade: dict) -> None:
        self.closed_trades_filepath.parent.mkdir(parents=True, exist_ok=True)
        with self.closed_trades_filepath.open("a", encoding="utf-8") as f:
            f.write(json.dumps(closed_trade, ensure_ascii=False) + "\n")

    def _load_state(self) -> dict:
        if not self.state_filepath.exists():
            return {"open_trades": {}, "updated_at": None}
        try:
            with self.state_filepath.open("r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return {"open_trades": {}, "updated_at": None}
            data.setdefault("open_trades", {})
            return data
        except Exception:
            return {"open_trades": {}, "updated_at": None}

    def _save_state(self) -> None:
        self.state["updated_at"] = datetime.now(timezone.utc).isoformat()
        self.state_filepath.parent.mkdir(parents=True, exist_ok=True)
        with self.state_filepath.open("w", encoding="utf-8") as f:
            json.dump(self.state, f, ensure_ascii=False, indent=2)

    def _resolve_qty(self, signal: dict) -> int:
        explicit = signal.get("qty")
        if explicit is not None:
            try:
                return max(1, int(float(explicit)))
            except Exception:
                return self.default_qty
        return self.default_qty

    def _normalize_broker_symbol(self, symbol: Any, asset_type: str) -> str:
        if symbol is None:
            return ""
        text = str(symbol).strip().upper()
        if asset_type in self.SUPPORTED_ASSETS:
            return text
        return text.replace("=X", "")

    def _map_action(self, action: Any) -> tuple[Optional[str], Optional[str]]:
        action = str(action or "").lower()
        if action in {"buy", "long", "buy_call"}:
            return "buy", "long"
        if action in {"sell", "short", "buy_put"}:
            return "sell", "short"
        return None, None

    def _is_time_exit_due(self, trade: dict) -> bool:
        entry_time = trade.get("entry_time")
        if not entry_time:
            return False
        try:
            entry_dt = datetime.fromisoformat(str(entry_time).replace("Z", "+00:00"))
        except Exception:
            return False
        return datetime.now(timezone.utc) >= entry_dt + timedelta(minutes=self.max_holding_minutes)

    def _hit_target(self, position_side: str, current_price: float, target: float) -> bool:
        if current_price <= 0 or target <= 0:
            return False
        if position_side == "long":
            return current_price >= target
        return current_price <= target

    def _hit_stop(self, position_side: str, current_price: float, stop: float) -> bool:
        if current_price <= 0 or stop <= 0:
            return False
        if position_side == "long":
            return current_price <= stop
        return current_price >= stop

    def _pnl(self, position_side: str, entry: float, exit_price: float) -> float:
        if position_side == "long":
            return exit_price - entry
        return entry - exit_price

    def _classify_result(self, reason: str, pnl: float) -> str:
        if reason == "target_hit":
            return "win"
        if reason == "stop_hit":
            return "loss"
        if pnl > 0:
            return "win"
        if pnl < 0:
            return "loss"
        return "breakeven"

    def _safe_float(self, value: Any, default: float = 0.0) -> float:
        try:
            if value is None or value == "":
                return default
            return float(value)
        except Exception:
            return default

    def _safe_len(self, value: Any) -> int:
        try:
            return len(value)
        except Exception:
            return 0
