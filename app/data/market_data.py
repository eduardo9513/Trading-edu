from dataclasses import dataclass
from datetime import datetime, timezone
import math
from typing import Optional

import pandas as pd
import pytz

try:
    import yfinance as yf
except Exception:  # pragma: no cover - optional dependency
    yf = None


@dataclass
class MarketSnapshot:
    symbol: str
    asset_type: str
    timeframe: str
    data: pd.DataFrame
    timestamp: str


class LiveMarketDataProvider:
    def get_multi_tf(self, symbol: str, asset_type: str) -> dict:
        clean_symbol = self._normalize_symbol(symbol)
        print(f"[*] Descargando datos de mercado para {clean_symbol}...")

        snapshots = {
            "1d": self._fetch_snapshot(clean_symbol, asset_type, "1d", "1d", "1y"),
            "1h": self._fetch_snapshot(clean_symbol, asset_type, "1h", "60m", "60d"),
            "15m": self._fetch_snapshot(clean_symbol, asset_type, "15m", "15m", "60d"),
            "5m": self._fetch_snapshot(clean_symbol, asset_type, "5m", "5m", "30d"),
        }

        last_price = 0.0
        latest_snapshot_time = None
        # Determinar precio más reciente y timestamp del snapshot más fino disponible
        for tf in ("5m", "15m", "1h", "1d"):
            snap = snapshots.get(tf)
            if snap is not None and not snap.data.empty:
                last_price = float(snap.data["Close"].iloc[-1])
                latest_snapshot_time = snap.timestamp
                break

        # Hora actual en UTC. Antes se generaba una hora en NY con sufijo Z,
        # lo que hacía que el validador interpretara el dato con varias horas
        # de retraso y descartara snapshots válidos como "stale_data".
        current_time = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        return {
            "symbol": symbol,
            "asset_type": asset_type,
            "last_price": round(last_price, 6) if last_price else 0.0,
            "snapshots": snapshots,
            "current_time": current_time,
            "latest_snapshot_time": latest_snapshot_time,
        }

    def _normalize_symbol(self, symbol: str) -> str:
        symbol = symbol.strip().upper()
        if symbol.endswith("=X=X"):
            return symbol[:-2]
        if symbol in {"EURUSD", "GBPUSD", "USDJPY", "AUDUSD"}:
            return f"{symbol}=X"
        return symbol

    def _fetch_snapshot(self, symbol: str, asset_type: str, tf_name: str, yf_interval: str, yf_period: str) -> MarketSnapshot:
        df = self._download_history(symbol, yf_interval, yf_period)
        if df.empty:
            df = self._synthetic_history(symbol, tf_name)

        df = self._standardize_df(df).tail(300)
        if not df.empty:
            last_idx = df.index[-1]
            # Yahoo suele devolver índices timezone-aware en America/New_York.
            # Convertimos a UTC antes de escribir el sufijo Z.
            if getattr(last_idx, "tzinfo", None) is None:
                last_idx = pytz.UTC.localize(last_idx)
            else:
                last_idx = last_idx.tz_convert("UTC")
            timestamp = last_idx.strftime("%Y-%m-%dT%H:%M:%SZ")
        else:
            timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return MarketSnapshot(symbol=symbol, asset_type=asset_type, timeframe=tf_name, data=df, timestamp=timestamp)

    def _download_history(self, symbol: str, interval: str, period: str) -> pd.DataFrame:
        if yf is None:
            print(" [!] yfinance no está instalado. Se usará una serie sintética solo para pruebas locales.")
            return pd.DataFrame()
        try:
            ticker = yf.Ticker(symbol)
            df = ticker.history(interval=interval, period=period, auto_adjust=False)
            return df if isinstance(df, pd.DataFrame) else pd.DataFrame()
        except Exception as e:
            print(f" [!] No se pudieron descargar datos reales para {symbol} ({interval}): {e}")
            return pd.DataFrame()

    def _standardize_df(self, df: pd.DataFrame) -> pd.DataFrame:
        if df is None or df.empty:
            return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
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
            out.index = pd.date_range(end=pd.Timestamp.utcnow(), periods=len(out), freq="D", tz="UTC")
        elif out.index.tz is None:
            out.index = out.index.tz_localize("UTC")
        return out[["Open", "High", "Low", "Close", "Volume"]].sort_index()

    def _synthetic_history(self, symbol: str, timeframe: str) -> pd.DataFrame:
        freq_map = {"5m": "5min", "15m": "15min", "1h": "1h", "1d": "1D"}
        periods_map = {"5m": 300, "15m": 300, "1h": 300, "1d": 365}
        freq = freq_map.get(timeframe, "1h")
        periods = periods_map.get(timeframe, 300)
        end = pd.Timestamp.utcnow().floor("min")
        index = pd.date_range(end=end, periods=periods, freq=freq, tz="UTC")
        base = 100 + (sum(ord(ch) for ch in symbol) % 25)
        rows = []
        for i, ts in enumerate(index):
            drift = i * 0.03
            wave = math.sin(i / 9.0) * 1.5
            close = base + drift + wave
            open_ = close - math.sin(i / 5.0) * 0.4
            high = max(open_, close) + 0.6
            low = min(open_, close) - 0.6
            volume = 1000 + (i % 40) * 25
            rows.append((open_, high, low, close, volume))
        return pd.DataFrame(rows, index=index, columns=["Open", "High", "Low", "Close", "Volume"])
