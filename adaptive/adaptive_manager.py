import pandas as pd
import os


class AdaptiveManager:
    def __init__(self, path="trades_history.csv"):
        self.path = path

    def record_trade(self, trade):
        signal = trade.get("signal", {})
        result = trade.get("execution_result", {})

        row = {
            "volatility": signal.get("volatility", 0),
            "trend_strength": signal.get("trend_strength", 0),
            "volume_ratio": signal.get("volume_ratio", 0),
            "confidence": signal.get("confidence", 0),
            "rr": signal.get("rr", 0),
            "win": 1 if result.get("pnl", 0) > 0 else 0
        }

        df = pd.DataFrame([row])

        if os.path.exists(self.path):
            df.to_csv(self.path, mode="a", header=False, index=False)
        else:
            df.to_csv(self.path, index=False)

        print("📚 Trade guardado para ML")