def detect_candle_pattern(row) -> str:
    body = abs(row["close"] - row["open"])
    rng = max(row["high"] - row["low"], 1e-9)
    upper = row["high"] - max(row["open"], row["close"])
    lower = min(row["open"], row["close"]) - row["low"]

    if row["close"] > row["open"] and body / rng > 0.6:
        return "strong_green"
    if row["close"] < row["open"] and body / rng > 0.6:
        return "strong_red"
    if lower > body * 2 and upper < body:
        return "hammer"
    if upper > body * 2 and lower < body:
        return "hanger"
    return "neutral"
