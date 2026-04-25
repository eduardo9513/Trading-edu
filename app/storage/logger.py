import json
import os
from datetime import datetime


class JsonlLogger:
    def __init__(self, filepath="trading_logs.jsonl"):
        self.filepath = filepath
        os.makedirs(os.path.dirname(self.filepath) if os.path.dirname(self.filepath) else ".", exist_ok=True)

    def save(self, data: dict):
        now_ts = datetime.now().isoformat()
        data["timestamp"] = now_ts

        signal = data.get("signal", {}) or {}
        execution_result = data.get("execution_result", {}) or {}
        log_entry = {
            "timestamp": now_ts,
            "scan_time": data.get("current_time"),
            "symbol": data.get("symbol"),
            "asset_type": data.get("asset_type"),
            "regime": data.get("regime", {}).get("regime", "unknown") if isinstance(data.get("regime"), dict) else data.get("regime", "unknown"),
            "strategy": signal.get("selected_strategy", "none"),
            "decision": signal.get("decision", "no_trade"),
            "confidence": signal.get("confidence", 0.0),
            "news_conflict": signal.get("macro_conflict", False),
            "execution_result": execution_result,
            "raw_signal": signal,
        }

        with open(self.filepath, "a", encoding="utf-8") as f:
            f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
