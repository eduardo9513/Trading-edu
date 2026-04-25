import json
import os
from datetime import datetime

STATE_FILE = "risk_state.json"


class GlobalRiskManager:

    def __init__(self):
        self.state = self._load()

    def _load(self):
        if os.path.exists(STATE_FILE):
            with open(STATE_FILE, "r") as f:
                return json.load(f)
        return {
            "daily_pnl": 0.0,
            "trades_today": 0,
            "date": self._today()
        }

    def _save(self):
        with open(STATE_FILE, "w") as f:
            json.dump(self.state, f)

    def _today(self):
        return datetime.now().strftime("%Y-%m-%d")

    def reset_if_new_day(self):
        if self.state["date"] != self._today():
            self.state = {
                "daily_pnl": 0.0,
                "trades_today": 0,
                "date": self._today()
            }
            self._save()

    def can_trade(self):
        self.reset_if_new_day()

        if self.state["daily_pnl"] < -100:  # pérdida diaria máxima
            return False, "Max daily loss reached"

        if self.state["trades_today"] >= 10:
            return False, "Max trades per day reached"

        return True, None

    def record_trade(self, pnl):
        self.state["daily_pnl"] += pnl
        self.state["trades_today"] += 1
        self._save()