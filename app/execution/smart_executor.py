import time


class SmartExecutor:

    def __init__(self, broker):
        self.broker = broker

    def execute(self, signal):
        if signal.get("decision") != "enter_now":
            return {"status": "skipped"}

        try:
            order = {
                "symbol": signal["symbol"],
                "qty": signal.get("position_size", 1),
                "side": "buy" if "call" in signal.get("action", "") else "sell",
                "type": "market",
                "time_in_force": "gtc"
            }

            print("📡 Enviando orden:", order)

            result = self.broker.submit_order(**order)

            return {
                "status": "filled",
                "order_id": result.id,
            }

        except Exception as e:
            print("❌ EXECUTION ERROR:", e)
            return {"status": "error", "error": str(e)}