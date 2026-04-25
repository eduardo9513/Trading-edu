from app.utils.enums import Decision


class PaperExecutor:
    def __init__(self):
        pass

    def execute(self, signal: dict) -> dict:
        """
        Registra una entrada simulada.
        El cierre real del trade se resuelve en el replay usando velas futuras.
        """
        decision = signal.get("decision")
        if decision != Decision.ENTER_NOW.value:
            return {
                "status": "skipped",
                "message": f"Operación omitida. Decisión fue: {decision}",
            }

        return {
            "status": "entered",
            "action": signal.get("action"),
            "entry_price": signal.get("entry"),
            "target": signal.get("target_1"),
            "target_2": signal.get("target_2"),
            "stop": signal.get("stop"),
            "message": "Entrada simulada registrada. Pendiente de resolución con velas futuras.",
        }
