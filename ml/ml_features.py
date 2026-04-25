import numpy as np

def build_features(context, signal):
    return [
        context.get("rsi", 50),
        context.get("volatility", 0),
        context.get("trend", 0),
        context.get("last_price", 0),

        signal.get("confidence", 0),
        hash(signal.get("selected_strategy", "none")) % 1000,

        # 🔥 NUEVAS FEATURES
        context.get("rsi", 50) * context.get("trend", 0),
        context.get("volatility", 0) * context.get("last_price", 0),
        context.get("last_price", 0) - context.get("prev_price", 0),
        context.get("high", 0) - context.get("low", 0),
    ]
"momentum": context.get("last_price", 0) - context.get("prev_price", 0),
"range": context.get("high", 0) - context.get("low", 0),