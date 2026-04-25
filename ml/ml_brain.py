import joblib
import os

class MLBrain:

    def __init__(self):
        self.model = None

        if os.path.exists("ml/model.pkl"):
            self.model = joblib.load("ml/model.pkl")

    def predict(self, context, signal):

        if not self.model:
            return 0.5

        features = [
            context.get("volatility", 0),
            signal.get("confidence", 0),
            signal.get("rr", 0),
        ]

        prob = self.model.predict_proba([features])[0][1]

        return float(prob)