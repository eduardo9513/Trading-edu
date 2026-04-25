from app.utils.enums import Decision
from ml.ml_brain import MLBrain
from risk.risk_filter import RiskFilter

def calculate_position_size(account_balance, risk_pct, entry, stop):
    if not entry or not stop:
        return 0
    risk_amount = account_balance * risk_pct
    risk_per_share = abs(entry - stop)
    if risk_per_share == 0:
        return 0
    return round(risk_amount / risk_per_share, 2)

class TradingOrchestrator:

    def __init__(self, data_provider, feature_builder, regime_classifier,
                 strategy_engine, llm_reasoner, risk_validator,
                 notifier, executor, logger, risk_config,
                 news_module=None, adaptive_manager=None):

        self.data_provider = data_provider
        self.feature_builder = feature_builder
        self.regime_classifier = regime_classifier
        self.strategy_engine = strategy_engine
        self.llm_reasoner = llm_reasoner
        self.risk_validator = risk_validator
        self.notifier = notifier
        self.executor = executor
        self.logger = logger
        self.risk_config = risk_config
        self.news_module = news_module
        self.adaptive_manager = adaptive_manager

        self.ml_brain = MLBrain()
        self.ml_risk = RiskFilter()

    def run_for_symbol(self, symbol: str, asset_type: str) -> dict:
        print(f"\n🔍 ANALIZANDO: {symbol}")

        market_context = self.data_provider.get_multi_tf(symbol, asset_type)
        if not market_context:
            return {"signal": None, "execution_result": None}

        features = self.feature_builder.build(market_context)

        context = {
            "symbol": symbol,
            "asset_type": asset_type,
            "last_price": float(market_context.get("last_price", 0.0) or 0.0),
            **features,
        }

        context["regime"] = self.regime_classifier.classify(context)

        strategy_results = self.strategy_engine.run(context)
        if not strategy_results:
            return {"signal": None, "execution_result": None}

        signal = self.llm_reasoner.reason(context, strategy_results, self.risk_config)

        # ML
        try:
            ml_prob = self.ml_brain.predict(context, signal)
            signal["ml_prob"] = ml_prob

            if ml_prob < 0.30:
                signal["decision"] = Decision.NO_TRADE.value

        except Exception as e:
            signal["ml_error"] = str(e)

        account_state = {"balance": 10000}

        if hasattr(self.executor, "get_account_state"):
            try:
                account_state = self.executor.get_account_state()
            except:
                pass

        size = calculate_position_size(
            account_balance=account_state.get("balance", 10000),
            risk_pct=0.01,
            entry=signal.get("entry"),
            stop=signal.get("stop"),
        )

        signal["position_size"] = size

        is_valid, errors = self.risk_validator.validate(
            signal,
            account_state=account_state,
            risk_config=self.risk_config,
            context=context,
        )

        if not is_valid:
            signal["decision"] = Decision.NO_TRADE.value
            signal["risk_errors"] = errors

        if signal.get("decision") == Decision.ENTER_NOW.value:
            execution_result = self.executor.execute(signal)
        else:
            execution_result = {"status": "skipped"}

        self.notifier.send(signal)

        try:
            self.logger.save({
                "symbol": symbol,
                "signal": signal,
                "execution_result": execution_result,
            })
        except:
            pass

        return {"signal": signal, "execution_result": execution_result}
