import math
from typing import Any

import pandas as pd

from app.features.models import Features5m, Features15m, Features1h, Features1d


class FeatureBuilder:
    REQUIRED_OHLCV = ["Open", "High", "Low", "Close", "Volume"]

    def build(self, raw_data: dict) -> dict:
        symbol = raw_data.get("symbol", "UNKNOWN")
        frames = self._extract_frames(raw_data)

        df_5m = self._prepare_frame(frames.get("5m"))
        df_15m = self._prepare_frame(frames.get("15m"))
        df_1h = self._prepare_frame(frames.get("1h"))
        df_1d = self._prepare_frame(frames.get("1d"))

        if df_15m.empty and not df_1h.empty:
            df_15m = df_1h.copy()
        if df_5m.empty and not df_15m.empty:
            df_5m = df_15m.copy()
        if df_1d.empty and not df_1h.empty:
            df_1d = self._resample_if_possible(df_1h, "1D")
            if df_1d.empty:
                df_1d = df_1h.copy()

        f5m = self._build_intraday_features(df_5m, df_1d, Features5m)
        f15m = self._build_intraday_features(df_15m, df_1d, Features15m)
        f1h = self._build_1h_features(symbol, df_1h if not df_1h.empty else df_15m)
        f1d = self._build_1d_features(df_1d if not df_1d.empty else df_1h)

        return {
            "features_5m": f5m,
            "features_15m": f15m,
            "features_1h": f1h,
            "features_1d": f1d,
        }

    def _extract_frames(self, raw_data: dict) -> dict[str, pd.DataFrame]:
        if isinstance(raw_data.get("historical_data"), pd.DataFrame):
            base = raw_data["historical_data"].copy()
            return {
                "5m": base.copy(),
                "15m": base.copy(),
                "1h": base.copy(),
                "1d": self._resample_if_possible(self._prepare_frame(base.copy()), "1D"),
            }

        snapshots = raw_data.get("snapshots")
        if isinstance(snapshots, dict):
            result: dict[str, pd.DataFrame] = {}
            for key, value in snapshots.items():
                if hasattr(value, "data"):
                    result[key] = value.data.copy()
                elif isinstance(value, pd.DataFrame):
                    result[key] = value.copy()
            return result

        if isinstance(snapshots, list) and snapshots:
            df = pd.DataFrame(snapshots)
            df = self._prepare_frame(df)
            return {
                "5m": self._resample_if_possible(df, "5min"),
                "15m": self._resample_if_possible(df, "15min"),
                "1h": self._resample_if_possible(df, "1h"),
                "1d": self._resample_if_possible(df, "1D"),
            }

        return {}

    def _prepare_frame(self, df: pd.DataFrame | None) -> pd.DataFrame:
        if df is None or not isinstance(df, pd.DataFrame) or df.empty:
            return pd.DataFrame(columns=self.REQUIRED_OHLCV)

        frame = df.copy()
        rename_map = {
            "open": "Open",
            "high": "High",
            "low": "Low",
            "close": "Close",
            "volume": "Volume",
            "adj close": "Adj Close",
            "adj_close": "Adj Close",
        }
        frame.rename(columns={c: rename_map.get(str(c).lower(), c) for c in frame.columns}, inplace=True)

        if "timestamp" in frame.columns and not isinstance(frame.index, pd.DatetimeIndex):
            frame["timestamp"] = pd.to_datetime(frame["timestamp"], errors="coerce", utc=True)
            frame = frame.dropna(subset=["timestamp"]).set_index("timestamp")

        if not isinstance(frame.index, pd.DatetimeIndex):
            try:
                frame.index = pd.to_datetime(frame.index, utc=True)
            except Exception:
                pass

        if isinstance(frame.index, pd.DatetimeIndex):
            frame = frame.sort_index()
            if frame.index.tz is None:
                frame.index = frame.index.tz_localize("UTC")

        for col in self.REQUIRED_OHLCV:
            if col not in frame.columns:
                frame[col] = 0.0
            frame[col] = pd.to_numeric(frame[col], errors="coerce").fillna(0.0)

        return frame[self.REQUIRED_OHLCV].copy()

    def _resample_if_possible(self, df: pd.DataFrame, rule: str) -> pd.DataFrame:
        if df is None or df.empty or not isinstance(df.index, pd.DatetimeIndex):
            return pd.DataFrame(columns=self.REQUIRED_OHLCV)
        out = (
            df.resample(rule)
            .agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"})
            .dropna(subset=["Open", "High", "Low", "Close"])
        )
        return out if not out.empty else pd.DataFrame(columns=self.REQUIRED_OHLCV)

    def _build_intraday_features(self, df: pd.DataFrame, df_daily: pd.DataFrame, cls: Any):
        if df.empty or len(df) < 5:
            return cls()

        working = df.copy()
        close = working["Close"]
        working["ema20"] = close.ewm(span=20, adjust=False).mean()
        working["rsi14"] = self._rsi(close, 14)
        working["atr14"] = self._atr(working, 14)
        typical_price = (working["High"] + working["Low"] + working["Close"]) / 3.0
        volume_cumsum = working["Volume"].replace(0, pd.NA).cumsum()
        working["vwap"] = (typical_price * working["Volume"]).cumsum() / volume_cumsum
        working["vol_sma20"] = working["Volume"].rolling(20, min_periods=1).mean()

        last = working.iloc[-1]
        vwap_val = float(last["vwap"]) if pd.notna(last["vwap"]) else 0.0
        close_price = float(last["Close"])
        dist_vwap = ((close_price - vwap_val) / vwap_val * 100.0) if vwap_val else 0.0
        avg_vol = float(last["vol_sma20"]) if pd.notna(last["vol_sma20"]) else 0.0
        rel_vol = (float(last["Volume"]) / avg_vol) if avg_vol > 0 else 1.0
        trend = "bullish" if close_price >= float(last["ema20"]) else "bearish"
        gap_pct = self._gap_pct(df, df_daily)

        return cls(
            rsi=float(last["rsi14"]) if pd.notna(last["rsi14"]) else 50.0,
            distance_to_vwap=float(dist_vwap),
            rel_volume=float(rel_vol),
            candle_pattern=self._detect_candle_pattern(last),
            atr=float(last["atr14"]) if pd.notna(last["atr14"]) else 0.0,
            trend=trend,
            gap_pct=float(gap_pct),
        )

    def _build_1h_features(self, symbol: str, df: pd.DataFrame) -> Features1h:
        if df.empty or len(df) < 5:
            return Features1h(symbol=symbol)

        working = df.copy()
        close = working["Close"]
        working["ema20"] = close.ewm(span=20, adjust=False).mean()
        working["ema40"] = close.ewm(span=40, adjust=False).mean()
        working["ema100"] = close.ewm(span=100, adjust=False).mean()
        working["atr14"] = self._atr(working, 14)
        last = working.iloc[-1]

        ema20 = float(last["ema20"])
        ema40 = float(last["ema40"])
        ema100 = float(last["ema100"])
        atr = float(last["atr14"]) if pd.notna(last["atr14"]) else 0.0
        close_price = float(last["Close"])
        distance_to_ema40 = close_price - ema40

        if ema20 > ema40 > ema100:
            trend = "bullish"
        elif ema20 < ema40 < ema100:
            trend = "bearish"
        else:
            trend = "neutral"

        return Features1h(
            symbol=symbol,
            ema40=ema40,
            ema20=ema20,
            ema100=ema100,
            atr=atr,
            distance_to_ema40=distance_to_ema40,
            trend=trend,
        )

    def _build_1d_features(self, df: pd.DataFrame) -> Features1d:
        if df.empty or len(df) < 2:
            return Features1d()

        working = df.copy()
        close = working["Close"]
        working["ema20"] = close.ewm(span=20, adjust=False).mean()
        working["ema40"] = close.ewm(span=40, adjust=False).mean()
        working["atr14"] = self._atr(working, 14)
        last = working.iloc[-1]

        ema20 = float(last["ema20"])
        ema40 = float(last["ema40"])
        trend = "bullish" if ema20 >= ema40 else "bearish"
        prev_close = float(working["Close"].iloc[-2]) if len(working) >= 2 else 0.0

        return Features1d(
            trend=trend,
            atr=float(last["atr14"]) if pd.notna(last["atr14"]) else 0.0,
            prev_close=prev_close,
        )

    def _gap_pct(self, df_intraday: pd.DataFrame, df_daily: pd.DataFrame) -> float:
        if df_intraday.empty:
            return 0.0
        intraday_open = float(df_intraday["Open"].iloc[-1])

        prev_close = 0.0
        if df_daily is not None and not df_daily.empty and len(df_daily) >= 2:
            prev_close = float(df_daily["Close"].iloc[-2])
        elif len(df_intraday) >= 2:
            prev_close = float(df_intraday["Close"].iloc[-2])

        if not prev_close:
            return 0.0
        return ((intraday_open - prev_close) / prev_close) * 100.0

    def _rsi(self, series: pd.Series, length: int = 14) -> pd.Series:
        delta = series.diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)
        avg_gain = gain.ewm(alpha=1 / length, adjust=False, min_periods=length).mean()
        avg_loss = loss.ewm(alpha=1 / length, adjust=False, min_periods=length).mean()
        rs = avg_gain / avg_loss.replace(0, pd.NA)
        rsi = 100 - (100 / (1 + rs))
        return rsi.fillna(50.0)

    def _atr(self, df: pd.DataFrame, length: int = 14) -> pd.Series:
        prev_close = df["Close"].shift(1)
        tr_components = pd.concat(
            [
                (df["High"] - df["Low"]).abs(),
                (df["High"] - prev_close).abs(),
                (df["Low"] - prev_close).abs(),
            ],
            axis=1,
        )
        tr = tr_components.max(axis=1)
        return tr.ewm(alpha=1 / length, adjust=False, min_periods=1).mean()

    def _detect_candle_pattern(self, candle: pd.Series) -> str:
        o = float(candle.get("Open", 0.0))
        c = float(candle.get("Close", 0.0))
        h = float(candle.get("High", 0.0))
        l = float(candle.get("Low", 0.0))

        full_range = max(h - l, 1e-9)
        body = abs(c - o)
        upper_wick = h - max(o, c)
        lower_wick = min(o, c) - l

        if body <= full_range * 0.1:
            return "doji"

        if c > o:
            if lower_wick > body * 2 and upper_wick < body:
                return "hammer"
            return "strong_green" if body > full_range * 0.6 else "weak_green"

        if o > c:
            if upper_wick > body * 2 and lower_wick < body:
                return "hanger"
            return "strong_red" if body > full_range * 0.6 else "weak_red"

        return "doji"
