from dataclasses import dataclass


@dataclass
class Features5m:
    rsi: float = 50.0
    distance_to_vwap: float = 0.0
    rel_volume: float = 1.0
    candle_pattern: str = "unknown"
    atr: float = 0.0
    trend: str = "neutral"
    gap_pct: float = 0.0


@dataclass
class Features15m:
    rsi: float = 50.0
    distance_to_vwap: float = 0.0
    rel_volume: float = 1.0
    candle_pattern: str = "unknown"
    atr: float = 0.0
    trend: str = "neutral"
    gap_pct: float = 0.0


@dataclass
class Features1h:
    symbol: str = "UNKNOWN"
    ema40: float = 0.0
    ema20: float = 0.0
    ema100: float = 0.0
    atr: float = 0.0
    distance_to_ema40: float = 0.0
    trend: str = "neutral"


@dataclass
class Features1d:
    trend: str = "neutral"
    atr: float = 0.0
    prev_close: float = 0.0
