# app/memory/trade_memory.py
import json
import os

class TradeMemory:
    def __init__(self, log_filepath="trading_logs.jsonl"):
        self.log_filepath = log_filepath

    def get_similar_cases(self, strategy_name: str, regime_name: str, limit=3) -> list:
        """
        Busca en el historial los casos más recientes donde se aplicó 
        la misma estrategia en el mismo régimen de mercado.
        """
        similar_cases = []
        if not os.path.exists(self.log_filepath):
            return similar_cases

        try:
            with open(self.log_filepath, "r", encoding="utf-8") as f:
                lines = f.readlines()
                
                # Leemos de abajo hacia arriba (los más recientes primero)
                for line in reversed(lines):
                    if not line.strip(): continue
                    trade = json.loads(line)
                    
                    # Coincidencia de patrón: Misma estrategia y mismo régimen
                    if trade.get("strategy") == strategy_name and trade.get("regime") == regime_name:
                        similar_cases.append({
                            "fecha": trade.get("timestamp", "")[:10],
                            "activo": trade.get("symbol"),
                            "decision_tomada": trade.get("decision"),
                            "resultado_ejecucion": trade.get("execution_result", {}).get("status", "Simulado/Desconocido")
                        })
                        
                        if len(similar_cases) >= limit:
                            break
        except Exception as e:
            print(f" [X] Error leyendo memoria: {e}")
            
        return similar_cases