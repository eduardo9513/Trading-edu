import json
import math
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta

import pandas as pd
import pytz
from dotenv import load_dotenv

try:
    import yfinance as yf
except Exception:  # pragma: no cover - optional dependency
    yf = None

from app.adaptation import AdaptiveManager
from app.config import load_settings
from app.execution.paper_executor import PaperExecutor
from app.features.feature_builder import FeatureBuilder
from app.llm.reasoner import GeminiReasoner
from app.notifications.telegram import TelegramNotifier
from app.orchestrator import TradingOrchestrator
from app.regime.classifier import RegimeClassifier
from app.risk.validator import RiskValidator
from app.storage.logger import JsonlLogger
from app.strategies.ema_pullback import Ema40PullbackStrategy
from app.strategies.engine import StrategyEngine
from app.strategies.fx_london_breakout import FxLondonBreakoutStrategy
from app.strategies.gap_floor_break import GapFloorBreakPutStrategy
from app.strategies.gap_up_continuation import GapUpContinuationStrategy


class SilentNotifier:
    def send(self, signal: dict):
        return None


class MultiAssetReplayDataProvider:
    def __init__(self, assets: list, start_date: str, end_date: str, max_holding_bars: int = 26):
        self.simulated_now = None
        self.data_cache: dict[str, pd.DataFrame] = {}
        self.source_meta: dict[str, dict] = {}
        self.max_holding_bars = max_holding_bars
        self.ny_tz = pytz.timezone("America/New_York")

        start_ts = pd.Timestamp(start_date)
        end_ts = pd.Timestamp(end_date)
        self.interval = self._choose_interval(start_ts, end_ts)
        self.synthetic_freq = self._interval_to_pandas_freq(self.interval)

        print(f"\n[📥] Descargando base de datos histórica ({start_date} al {end_date})...")
        print(f"[🧪] Intervalo base seleccionado para el replay: {self.interval}")
        for item in assets:
            sym = item["symbol"]
            yf_sym = self._normalize_symbol(sym, item["asset_type"])
            df, source_info = self._download_history(yf_sym, start_date, end_date)
            if df.empty:
                df = self._synthetic_history(sym, start_date, end_date, item["asset_type"])
                source_info = {"interval": self.interval, "synthetic": True, "source": "synthetic_fallback"}
                print(f"  └ ⚠️ {sym}: usando datos sintéticos de respaldo ({len(df)} velas).")
            else:
                print(f"  └ ✅ {sym}: {len(df)} velas cargadas ({source_info['interval']}, fuente real).")
            self.data_cache[sym] = self._standardize_df(df)
            self.source_meta[sym] = source_info

    def _choose_interval(self, start_ts: pd.Timestamp, end_ts: pd.Timestamp) -> str:
        today = pd.Timestamp.now().normalize()
        age_days = max(0, (today - end_ts.normalize()).days)
        span_days = max(1, (end_ts - start_ts).days + 1)
        if age_days > 729 or span_days > 729:
            return "1d"
        if age_days > 60 or span_days > 59:
            return "1h"
        return "15m"

    def _interval_to_pandas_freq(self, interval: str) -> str:
        return {"15m": "15min", "1h": "1h", "1d": "1D"}.get(interval, "1h")

    def _normalize_symbol(self, symbol: str, asset_type: str) -> str:
        symbol = symbol.strip().upper()
        if symbol.endswith("=X=X"):
            symbol = symbol[:-2]
        if asset_type == "forex" and symbol in {"EURUSD", "GBPUSD", "USDJPY", "AUDUSD"}:
            symbol = f"{symbol}=X"
        return symbol

    def _download_history(self, symbol: str, start_date: str, end_date: str) -> tuple[pd.DataFrame, dict]:
        if yf is None:
            return pd.DataFrame(), {"interval": self.interval, "synthetic": True, "source": "yfinance_missing"}

        intervals = [self.interval]
        if self.interval == "15m":
            intervals += ["1h", "1d"]
        elif self.interval == "1h":
            intervals += ["1d"]

        final_end = (pd.Timestamp(end_date) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        for interval in intervals:
            try:
                df = yf.download(
                    tickers=symbol,
                    start=start_date,
                    end=final_end,
                    interval=interval,
                    progress=False,
                    auto_adjust=False,
                )
                if isinstance(df, pd.DataFrame) and not df.empty:
                    return df, {"interval": interval, "synthetic": False, "source": "yfinance"}
            except Exception:
                continue
        return pd.DataFrame(), {"interval": intervals[-1], "synthetic": True, "source": "download_failed"}

    def _standardize_df(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        if isinstance(out.columns, pd.MultiIndex):
            out.columns = out.columns.get_level_values(0)
        rename = {"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"}
        out.rename(columns={c: rename.get(str(c).lower(), c) for c in out.columns}, inplace=True)
        for col in ["Open", "High", "Low", "Close", "Volume"]:
            if col not in out.columns:
                out[col] = 0.0
            out[col] = pd.to_numeric(out[col], errors="coerce").fillna(0.0)
        if not isinstance(out.index, pd.DatetimeIndex):
            out.index = pd.date_range(end=pd.Timestamp.now(tz="America/New_York"), periods=len(out), freq=self.synthetic_freq, tz="America/New_York")
        elif out.index.tz is None:
            out.index = out.index.tz_localize("UTC").tz_convert("America/New_York")
        else:
            out.index = out.index.tz_convert("America/New_York")
        return out[["Open", "High", "Low", "Close", "Volume"]].sort_index()

    def _synthetic_history(self, symbol: str, start_date: str, end_date: str, asset_type: str) -> pd.DataFrame:
        start = pd.Timestamp(start_date, tz="America/New_York")
        end = pd.Timestamp(end_date, tz="America/New_York")
        index = pd.date_range(start=start, end=end + pd.Timedelta(hours=23, minutes=45), freq=self.synthetic_freq, tz="America/New_York")
        base = 100 + (sum(ord(ch) for ch in symbol) % 25)
        rows = []
        scale = 0.01 if asset_type == "forex" else 1.0
        drift_step = 0.008 if self.synthetic_freq in {"5min", "15min"} else 0.03 if self.synthetic_freq == "1h" else 0.12
        for i, _ in enumerate(index):
            drift = i * drift_step * scale
            cycle = math.sin(i / 8.0) * 1.1 * scale
            close = base * scale + drift + cycle
            open_ = close - math.sin(i / 5.0) * 0.3 * scale
            high = max(open_, close) + 0.5 * scale
            low = min(open_, close) - 0.5 * scale
            volume = 1000 + (i % 24) * 35
            rows.append((open_, high, low, close, volume))
        return pd.DataFrame(rows, index=index, columns=["Open", "High", "Low", "Close", "Volume"])

    def set_time(self, simulated_time):
        self.simulated_now = simulated_time

    def get_multi_tf(self, symbol: str, asset_type: str) -> dict:
        df = self.data_cache.get(symbol)
        if df is None or df.empty or self.simulated_now is None:
            return {"symbol": symbol, "asset_type": asset_type, "last_price": 0.0, "historical_data": pd.DataFrame(), "current_time": None}

        past_data = df[df.index <= self.simulated_now].copy()
        if past_data.empty:
            return {"symbol": symbol, "asset_type": asset_type, "last_price": 0.0, "historical_data": pd.DataFrame(), "current_time": None}

        last_price = float(past_data["Close"].iloc[-1])
        return {
            "symbol": symbol,
            "asset_type": asset_type,
            "last_price": round(last_price, 6),
            "historical_data": past_data,
            "current_time": self.simulated_now.isoformat(),
            "data_source": self.source_meta.get(symbol, {}),
        }

    def simulate_trade(self, symbol: str, action: str, entry_time, entry_price, stop, target_1, target_2=None) -> dict:
        df = self.data_cache.get(symbol)
        if df is None or df.empty:
            return {
                "status": "breakeven",
                "exit_reason": "no_data",
                "exit_price": entry_price,
                "pnl": 0.0,
                "rr_real": 0.0,
                "bars_held": 0,
            }

        if entry_time is None:
            entry_ts = self.simulated_now
        else:
            entry_ts = pd.Timestamp(entry_time)
            if entry_ts.tzinfo is None:
                entry_ts = self.ny_tz.localize(entry_ts)
            else:
                entry_ts = entry_ts.tz_convert("America/New_York")

        direction = self._direction_from_action(action)
        entry = float(entry_price or 0.0)
        stop_val = float(stop or 0.0)
        target_val = float(target_1 or 0.0)
        risk_per_unit = abs(entry - stop_val)

        future = df[df.index > entry_ts].copy()
        same_day = future[future.index.date == entry_ts.date()]
        window = same_day.head(self.max_holding_bars) if not same_day.empty else future.head(self.max_holding_bars)

        if window.empty or entry <= 0 or risk_per_unit <= 0 or direction is None:
            return {
                "status": "breakeven",
                "exit_reason": "no_future_bars",
                "exit_price": round(entry, 6),
                "exit_time": entry_ts.isoformat(),
                "pnl": 0.0,
                "pnl_pct": 0.0,
                "rr_real": 0.0,
                "bars_held": 0,
                "side": direction or "unknown",
            }

        bars_held = 0
        exit_price = float(window["Close"].iloc[-1])
        exit_time = window.index[-1]
        exit_reason = "time_exit_end_of_day"
        status = "breakeven"

        for ts, row in window.iterrows():
            bars_held += 1
            high = float(row["High"])
            low = float(row["Low"])
            open_ = float(row["Open"])
            close_ = float(row["Close"])
            hit_target = self._hit_target(direction, high, low, target_val)
            hit_stop = self._hit_stop(direction, high, low, stop_val)

            if hit_target and hit_stop:
                exit_price, exit_reason = self._resolve_intrabar(direction, open_, target_val, stop_val)
                exit_time = ts
                break
            if hit_target:
                exit_price = target_val
                exit_reason = "target_hit"
                exit_time = ts
                break
            if hit_stop:
                exit_price = stop_val
                exit_reason = "stop_hit"
                exit_time = ts
                break

            exit_price = close_
            exit_time = ts

        pnl = self._pnl(direction, entry, exit_price)
        pnl_pct = (pnl / entry * 100.0) if entry else 0.0
        rr_real = (pnl / risk_per_unit) if risk_per_unit else 0.0

        if exit_reason == "target_hit":
            status = "win"
        elif exit_reason == "stop_hit":
            status = "loss"
        else:
            if pnl > 0:
                status = "win"
            elif pnl < 0:
                status = "loss"
            else:
                status = "breakeven"

        return {
            "status": status,
            "side": direction,
            "entry_price": round(entry, 6),
            "exit_price": round(float(exit_price), 6),
            "exit_time": exit_time.isoformat(),
            "exit_reason": exit_reason,
            "pnl": round(float(pnl), 6),
            "pnl_pct": round(float(pnl_pct), 6),
            "rr_real": round(float(rr_real), 6),
            "bars_held": bars_held,
            "target_reached": exit_reason == "target_hit",
            "stop_reached": exit_reason == "stop_hit",
        }

    def _direction_from_action(self, action: str) -> str | None:
        action = str(action or "").lower()
        if action in {"buy", "long", "buy_call"}:
            return "long"
        if action in {"sell", "short", "buy_put"}:
            return "short"
        return None

    def _hit_target(self, direction: str, high: float, low: float, target: float) -> bool:
        if direction == "long":
            return high >= target
        return low <= target

    def _hit_stop(self, direction: str, high: float, low: float, stop: float) -> bool:
        if direction == "long":
            return low <= stop
        return high >= stop

    def _resolve_intrabar(self, direction: str, open_price: float, target: float, stop: float) -> tuple[float, str]:
        if direction == "long":
            if open_price <= stop:
                return stop, "stop_hit"
            if open_price >= target:
                return target, "target_hit"
            return (stop, "stop_hit") if abs(open_price - stop) <= abs(target - open_price) else (target, "target_hit")
        if open_price >= stop:
            return stop, "stop_hit"
        if open_price <= target:
            return target, "target_hit"
        return (stop, "stop_hit") if abs(stop - open_price) <= abs(open_price - target) else (target, "target_hit")

    def _pnl(self, direction: str, entry: float, exit_price: float) -> float:
        if direction == "long":
            return exit_price - entry
        return entry - exit_price

    def source_summary(self) -> dict:
        synthetic = sorted([sym for sym, meta in self.source_meta.items() if meta.get("synthetic")])
        real = sorted([sym for sym, meta in self.source_meta.items() if not meta.get("synthetic")])
        return {
            "interval": self.interval,
            "synthetic_symbols": synthetic,
            "real_symbols": real,
        }


def enviar_reporte_simulacion(log_filepath: str, start_date: str, end_date: str, source_summary: dict | None = None):
    print("\n[📊] Calculando estadísticas globales...")
    total_trades = 0
    total_wins = 0
    total_losses = 0
    total_breakeven = 0
    total_pnl = 0.0
    total_rr = 0.0
    stats_por_estrategia = defaultdict(lambda: {"total": 0, "wins": 0, "losses": 0, "breakeven": 0, "pnl": 0.0, "rr": 0.0})

    if not os.path.exists(log_filepath):
        mensaje = ["El bot no registró operaciones en este periodo."]
    else:
        with open(log_filepath, "r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                trade = json.loads(line)
                if trade.get("decision") != "enter_now":
                    continue
                total_trades += 1
                estrategia = trade.get("strategy", "Desconocida")
                status = str(trade.get("execution_result", {}).get("status", "")).lower()
                pnl = float(trade.get("execution_result", {}).get("pnl", 0.0) or 0.0)
                rr = float(trade.get("execution_result", {}).get("rr_real", 0.0) or 0.0)

                stats = stats_por_estrategia[estrategia]
                stats["total"] += 1
                stats["pnl"] += pnl
                stats["rr"] += rr
                total_pnl += pnl
                total_rr += rr

                if status == "win":
                    stats["wins"] += 1
                    total_wins += 1
                elif status == "loss":
                    stats["losses"] += 1
                    total_losses += 1
                else:
                    stats["breakeven"] += 1
                    total_breakeven += 1

        global_wr = (total_wins / total_trades * 100.0) if total_trades else 0.0
        avg_rr = (total_rr / total_trades) if total_trades else 0.0
        mensaje = [
            f"📅 Simulador: {start_date} a {end_date}",
            f"🎯 Operaciones Totales: {total_trades}",
            f"✅ Wins: {total_wins} | ❌ Losses: {total_losses} | ⚪ Breakeven: {total_breakeven}",
            f"📈 Win rate real: {global_wr:.1f}%",
            f"💵 PnL neto (precio): {total_pnl:.2f}",
            f"📐 RR promedio real: {avg_rr:.2f}",
            "",
            "🏆 Rendimiento por estrategia:",
        ]
        for strat, stats in sorted(stats_por_estrategia.items()):
            if stats["total"] > 0:
                win_rate = (stats["wins"] / stats["total"]) * 100.0
                avg_rr_s = stats["rr"] / stats["total"]
                mensaje.append(
                    f"• {strat}: WR {win_rate:.1f}% ({stats['wins']}/{stats['total']}) | "
                    f"L {stats['losses']} | BE {stats['breakeven']} | PnL {stats['pnl']:.2f} | RR {avg_rr_s:.2f}"
                )
        if total_trades == 0:
            mensaje.append("El bot no operó en este periodo.")

    if source_summary:
        synthetic_symbols = source_summary.get("synthetic_symbols", [])
        real_symbols = source_summary.get("real_symbols", [])
        mensaje.extend(
            [
                "",
                f"🗂️ Intervalo usado: {source_summary.get('interval')}",
                f"📡 Activos con datos reales: {len(real_symbols)}",
                f"🧪 Activos con respaldo sintético: {len(synthetic_symbols)}",
            ]
        )
        if synthetic_symbols:
            mensaje.append("⚠️ Si hubo datos sintéticos, ese tramo del replay sirve para probar el motor, no para validar rentabilidad real.")

    TelegramNotifier().send({"symbol": "🏁 SIMULACIÓN TERMINADA", "decision": "REPORT", "reasons": mensaje})
    print(" [📨] Reporte de simulación enviado.")


def run_replay_simulation(start_date_str: str, end_date_str: str):
    print(f"\n🔄 INICIANDO LABORATORIO: Múltiples Activos ({start_date_str} al {end_date_str})")
    load_dotenv()
    settings = load_settings()
    activos = settings["assets"]["assets"]

    ny_tz = pytz.timezone("America/New_York")
    start_date = ny_tz.localize(datetime.strptime(start_date_str, "%Y-%m-%d"))
    end_date = ny_tz.localize(datetime.strptime(end_date_str, "%Y-%m-%d"))

    replay_provider = MultiAssetReplayDataProvider(activos, start_date_str, end_date_str)
    log_file = "replay_simulation_logs.jsonl"
    if os.path.exists(log_file):
        os.remove(log_file)
    if os.path.exists("adaptive_state_replay.json"):
        os.remove("adaptive_state_replay.json")

    adaptive_manager = AdaptiveManager(state_filepath="adaptive_state_replay.json")
    strategy_engine = StrategyEngine(
        [
            Ema40PullbackStrategy(),
            GapFloorBreakPutStrategy(),
            GapUpContinuationStrategy(),
            FxLondonBreakoutStrategy(),
        ],
        adaptive_manager=adaptive_manager,
    )

    orchestrator = TradingOrchestrator(
        data_provider=replay_provider,
        feature_builder=FeatureBuilder(),
        regime_classifier=RegimeClassifier(),
        strategy_engine=strategy_engine,
        llm_reasoner=GeminiReasoner(api_key=os.getenv("GEMINI_API_KEY")),
        risk_validator=RiskValidator(),
        notifier=SilentNotifier(),
        executor=PaperExecutor(),
        logger=JsonlLogger(filepath=log_file),
        risk_config=settings["risk"],
        news_module=None,
        adaptive_manager=adaptive_manager,
    )

    current_time = start_date
    dias_simulados = 0
    while current_time <= end_date:
        if current_time.weekday() < 5:
            simulated_scan_time = current_time.replace(hour=11, minute=0, second=0)
            replay_provider.set_time(simulated_scan_time)
            print(f"   [⏳] Analizando mercado el {simulated_scan_time.strftime('%Y-%m-%d')}")
            for item in activos:
                try:
                    orchestrator.run_for_symbol(item["symbol"], item["asset_type"])
                except Exception as e:
                    print(f"      [X] Error en {item['symbol']}: {e}")
            dias_simulados += 1
        current_time += timedelta(days=1)

    print(f"\n🏁 SIMULACIÓN DE {dias_simulados} DÍAS COMPLETADA.")
    enviar_reporte_simulacion(log_file, start_date_str, end_date_str, replay_provider.source_summary())


def _read_cli_dates() -> tuple[str, str]:
    default_start = os.getenv("REPLAY_START", "2025-01-01")
    default_end = os.getenv("REPLAY_END", "2025-06-30")
    if len(sys.argv) >= 3:
        return sys.argv[1], sys.argv[2]
    return default_start, default_end


if __name__ == "__main__":
    start_arg, end_arg = _read_cli_dates()
    run_replay_simulation(start_arg, end_arg)
