class RiskValidator:
    def validate(self, signal: dict, account_state: dict, risk_config: dict, context: dict | None = None, adaptive_manager=None) -> tuple[bool, list[str]]:
        errors = []
        cfg = dict(risk_config["risk"])

        if adaptive_manager is not None and context is not None:
            signal = adaptive_manager.annotate_signal(signal, context, risk_config)
            adaptive = signal.get("adaptive_state", {})
            if adaptive.get("disabled"):
                errors.append("estrategia desactivada por desempeño reciente")
            if adaptive.get("context_blocked"):
                errors.append("activo/horario bloqueado temporalmente por bajo rendimiento")
            cfg["min_rr"] = round(float(cfg.get("min_rr", 0)) + float(adaptive.get("min_rr_delta", 0.0)), 4)
            cfg["min_confidence"] = round(float(cfg.get("min_confidence", 0)) + float(adaptive.get("min_confidence_delta", 0.0)), 4)

        rr = signal.get("rr")
        confidence = float(signal.get("confidence", 0.0) or 0.0)

        if rr is None or rr < cfg["min_rr"]:
            errors.append(f"RR menor a {cfg['min_rr']}")
        if confidence < cfg["min_confidence"]:
            errors.append(f"confianza menor a {cfg['min_confidence']}")
        if account_state.get("open_positions", 0) >= cfg["max_open_positions"]:
            errors.append("máximo de posiciones abiertas alcanzado")
        if account_state.get("daily_loss_pct", 0.0) >= cfg["max_daily_loss_pct"]:
            errors.append("pérdida diaria máxima alcanzada")

        return (len(errors) == 0, errors)
