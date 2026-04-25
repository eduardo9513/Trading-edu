class StrategyEngine:
    def __init__(self, strategies: list, adaptive_manager=None):
        self.strategies = strategies
        self.adaptive_manager = adaptive_manager

    def run(self, context: dict) -> list:
        results = []
        for strategy in self.strategies:
            result = strategy.evaluate(context)
            if self.adaptive_manager is not None:
                result = self.adaptive_manager.apply_to_strategy_result(result, context)
            results.append(result)
        return sorted(results, key=lambda x: x.score, reverse=True)
