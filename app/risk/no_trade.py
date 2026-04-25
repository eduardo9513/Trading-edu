import pandas as pd


class NoTradeEngine:
    def evaluate(self, context: dict, action: str) -> tuple[bool, str]:
        regime_obj = context.get("regime", "unknown")
        regime = getattr(regime_obj, "regime", regime_obj)
        regime = str(regime).lower()
        # Suavizado: solo bloqueamos cuando el mercado está claramente "choppy".
        # Los regímenes laterales o de rango ya no se vetan de forma automática.
        if regime in ["choppy"]:
            return True, "🚫 Rango sucio: el mercado no tiene tendencia clara."

        df = self._extract_history(context)
        if df is None or df.empty or len(df) < 20 or "Volume" not in df.columns:
            return False, ""

        try:
            close_price = float(df["Close"].iloc[-1])
            atr = self._atr(df, 14)
            typical_price = (df["High"] + df["Low"] + df["Close"]) / 3
            rolling_vwap = (typical_price * df["Volume"]).rolling(20).sum() / df["Volume"].rolling(20).sum()
            current_vwap = float(rolling_vwap.iloc[-1]) if pd.notna(rolling_vwap.iloc[-1]) else close_price
            # Tolerancia más amplia alrededor del VWAP para no vetar señales por
            # desviaciones pequeñas o normales del precio.
            tolerance = max(0.0015 * max(close_price, 1.0), 0.40 * atr)

            if action in ["buy_call", "long", "buy"] and close_price < (current_vwap - tolerance):
                return True, f"🚫 Rechazo VWAP fuerte: compras bajo el VWAP ({current_vwap:.4f})."
            if action in ["buy_put", "short", "sell"] and close_price > (current_vwap + tolerance):
                return True, f"🚫 Soporte VWAP fuerte: cortos sobre el VWAP ({current_vwap:.4f})."

            vol_actual = float(df["Volume"].iloc[-1])
            vol_promedio = float(df["Volume"].rolling(20).mean().iloc[-1])
            if vol_promedio > 0:
                rvol = vol_actual / vol_promedio
                if rvol < 0.45:
                    return True, f"🚫 Volumen pobre: RVOL muy bajo ({rvol:.2f})."
        except Exception:
            return False, ""

        return False, "Camino libre"

    def _extract_history(self, context: dict) -> pd.DataFrame | None:
        if isinstance(context.get("historical_data"), pd.DataFrame):
            return self._normalize_df(context["historical_data"])
        snapshots = context.get("snapshots")
        if isinstance(snapshots, dict):
            for key in ("15m", "5m", "1h"):
                value = snapshots.get(key)
                df = getattr(value, "data", value)
                if isinstance(df, pd.DataFrame) and not df.empty:
                    return self._normalize_df(df)
        return None

    def _normalize_df(self, df: pd.DataFrame) -> pd.DataFrame:
        out = df.copy()
        out.rename(columns={"open": "Open", "high": "High", "low": "Low", "close": "Close", "volume": "Volume"}, inplace=True)
        return out

    def _atr(self, df: pd.DataFrame, period: int) -> float:
        high = df["High"]
        low = df["Low"]
        close = df["Close"]
        prev_close = close.shift(1)
        tr = pd.concat([
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ], axis=1).max(axis=1)
        atr = tr.ewm(alpha=1 / period, adjust=False, min_periods=period).mean().iloc[-1]
        return float(atr) if pd.notna(atr) else 0.0
