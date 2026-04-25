def detect_trend(df) -> str:
    closes = df["close"]
    if closes.iloc[-1] > closes.iloc[-20]:
        return "bullish"
    if closes.iloc[-1] < closes.iloc[-20]:
        return "bearish"
    return "neutral"

def swing_structure(df) -> str:
    recent = df["close"].tail(10)
    if recent.is_monotonic_increasing:
        return "HH_HL"
    if recent.is_monotonic_decreasing:
        return "LH_LL"
    return "mixed"
