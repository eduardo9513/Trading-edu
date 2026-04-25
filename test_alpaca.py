from app.execution.alpaca_executor import AlpacaPaperExecutor
broker = AlpacaPaperExecutor()
senal = {"symbol": "AAPL", "action": "long", "decision": "enter_now"}
broker.execute(senal)