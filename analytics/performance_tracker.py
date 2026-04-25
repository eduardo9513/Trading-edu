import csv
import os

class PerformanceTracker:

    def __init__(self):
        self.file = "data/training_data.csv"

    def record_trade(self, trade):

        row = [
            trade["signal"].get("confidence", 0),
            trade["signal"].get("rr", 0),
            trade["execution_result"].get("pnl", 0),
        ]

        file_exists = os.path.isfile(self.file)

        with open(self.file, "a", newline="") as f:
            writer = csv.writer(f)

            if not file_exists:
                writer.writerow(["confidence", "rr", "target"])

            writer.writerow(row)