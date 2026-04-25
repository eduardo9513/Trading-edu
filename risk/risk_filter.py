class RiskFilter:

    def approve(self, ml_prob, context=None):

        # modo realista
        if context:
            vol = context.get("volatility", 1)

            if vol > 2:
                min_prob = 0.60
            elif vol > 1:
                min_prob = 0.50
            else:
                min_prob = 0.45
        else:
            min_prob = 0.45

        return ml_prob >= min_prob