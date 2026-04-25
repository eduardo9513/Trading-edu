import json
import os
from copy import deepcopy
from dataclasses import replace
from datetime import datetime
from typing import Any


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except Exception:
        return default


from typing import Optional

try:
    # La nueva memoria reforzada ofrece un aprendizaje persistente
    # entre sesiones.  Si no se encuentra (por ejemplo al instalar sin
    # los nuevos módulos), seguirá funcionando sin memoria extra.
    from app.memory.reinforced_memory import ReinforcedMemory
except Exception:  # pragma: no cover - optional dependency
    ReinforcedMemory = None  # type: ignore


class AdaptiveManager:
    """
    Aprende localmente de los resultados cerrados de cada trade.
    Usa esa memoria para ajustar score, filtros y tamaño.
    """

    def __init__(
        self,
        state_filepath: str = "adaptive_state.json",
        memory_path: str | None = None,
        embedding_model: str | None = None,
        *,
        history_state_filepath: str | None = None,
        history_memory_path: str | None = None,
        min_history_weight: float = 0.1,
        history_decay_trades: int = 300,
    ) -> None:
        """
        Initialise the adaptive manager.

        Parameters
        ----------
        state_filepath: str
            Path to the JSON file that stores the adaptive state (statistics by
            strategy, asset and hour) for live trading.
        memory_path: str | None
            Optional path to persist the reinforced memory for live trading.  If provided and
            the ReinforcedMemory class is available, the manager will log
            each closed trade to this memory and use it to further adjust
            weighting based on similar historical experiences.
        embedding_model: str | None
            Name of the sentence‑transformer model to use for embeddings in
            the reinforced memory.  Ignored if memory_path is None.
        history_state_filepath: str | None
            Optional path to a JSON file containing adaptive statistics learnt from
            historical replay.  When present, these statistics are blended with the live
            state to provide priors.
        history_memory_path: str | None
            Optional path to a pickle file containing a reinforced memory learnt from
            historical replay.  When provided, the manager will query this memory in
            addition to the live memory.  The contribution of historical memories
            decays as more live trades are recorded.
        min_history_weight: float
            The minimum weight applied to historical statistics and memory as the number
            of live trades grows.  A value of 0.1 means that history will always
            contribute at least 10 % once there are many live trades.
        history_decay_trades: int
            The number of live trades over which the historical weight decays from 1 to
            min_history_weight.  For example, with 300, the first 0–300 live trades
            will gradually reduce the influence of history.
        """
        self.state_filepath = state_filepath
        self.state = self._load_state_from(state_filepath)
        # historical state is optional
        self.history_state_filepath = history_state_filepath
        self.history_state = None
        if history_state_filepath:
            self.history_state = self._load_state_from(history_state_filepath)
        self.min_history_weight = float(min_history_weight)
        self.history_decay_trades = int(history_decay_trades) if history_decay_trades > 0 else 1

        # initialise memories
        self._memory: Optional[ReinforcedMemory] = None
        self._history_memory: Optional[ReinforcedMemory] = None
        if ReinforcedMemory is not None and memory_path:
            try:
                self._memory = ReinforcedMemory(
                    embedding_model=embedding_model or "all-MiniLM-L6-v2",
                    index_path=memory_path,
                )
                self._memory.load(memory_path)
            except Exception as e:
                print(f" [!] No se pudo inicializar la memoria reforzada (live): {e}")
        if ReinforcedMemory is not None and history_memory_path:
            try:
                self._history_memory = ReinforcedMemory(
                    embedding_model=embedding_model or "all-MiniLM-L6-v2",
                    index_path=history_memory_path,
                )
                self._history_memory.load(history_memory_path)
            except Exception as e:
                print(f" [!] No se pudo inicializar la memoria reforzada histórica: {e}")

    def _default_state(self) -> dict:
        return {
            "version": 1,
            "updated_at": None,
            "closed_trades": 0,
            "by_strategy": {},
            "by_asset": {},
            "by_hour": {},
            "by_strategy_asset": {},
            "by_strategy_hour": {},
        }

    def _load_state_from(self, filepath: str) -> dict:
        """Loads an adaptive state from the given file.  If the file does not
        exist or cannot be parsed, returns a default blank state."""
        if not filepath or not os.path.exists(filepath):
            return self._default_state()
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            base = self._default_state()
            if isinstance(data, dict):
                base.update(data)
            return base
        except Exception:
            return self._default_state()

    # Backwards compatibility for any legacy usage
    def _load_state(self) -> dict:  # pragma: no cover
        return self._load_state_from(self.state_filepath)

    def save(self) -> None:
        self.state["updated_at"] = datetime.utcnow().isoformat() + "Z"
        folder = os.path.dirname(self.state_filepath)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(self.state_filepath, "w", encoding="utf-8") as f:
            json.dump(self.state, f, ensure_ascii=False, indent=2)

    def apply_to_strategy_result(self, result, context: dict):
        strategy = getattr(result, "strategy_name", "unknown")
        symbol = str(context.get("symbol", "UNKNOWN"))
        hour = self._extract_hour(context)
        adjustment = self.get_adjustments(strategy, symbol, hour)

        reasons = list(getattr(result, "reasons", []) or [])
        if adjustment["disabled"]:
            reasons.append("Estrategia desactivada temporalmente por bajo rendimiento reciente.")
            return replace(result, valid=False, score=0.0, reasons=reasons)

        new_score = round(_safe_float(getattr(result, "score", 0.0)) * adjustment["weight_multiplier"], 2)
        if abs(adjustment["weight_multiplier"] - 1.0) >= 0.02:
            reasons.append(f"ajuste adaptativo score x{adjustment['weight_multiplier']:.2f}")

        return replace(result, score=new_score, reasons=reasons)

    def get_risk_adjustments(self, strategy: str, symbol: str, hour: int) -> dict:
        adjustment = self.get_adjustments(strategy, symbol, hour)
        poor_context = adjustment["penalty_points"]
        good_context = adjustment["boost_points"]

        # Ajuste menos agresivo para no ahogar señales prometedoras por muestras pequeñas.
        min_rr_delta = min(0.25, max(-0.10, 0.08 * poor_context - 0.04 * good_context))
        min_conf_delta = min(0.08, max(-0.03, 0.02 * poor_context - 0.01 * good_context))
        size_multiplier = min(1.35, max(0.40, 1.0 + 0.08 * good_context - 0.12 * poor_context))

        return {
            **adjustment,
            "min_rr_delta": round(min_rr_delta, 4),
            "min_confidence_delta": round(min_conf_delta, 4),
            "size_multiplier": round(size_multiplier, 4),
        }

    def get_adjustments(self, strategy: str, symbol: str, hour: int) -> dict:
        # Merge live and historical stats with decaying weights
        strategy_stats = self._combine_stats("by_strategy", strategy)
        asset_stats = self._combine_stats("by_asset", symbol)
        hour_stats = self._combine_stats("by_hour", str(hour))
        sa_stats = self._combine_stats("by_strategy_asset", f"{strategy}|{symbol}")
        sh_stats = self._combine_stats("by_strategy_hour", f"{strategy}|{hour}")

        all_stats = [strategy_stats, asset_stats, hour_stats, sa_stats, sh_stats]
        penalty_points = 0
        boost_points = 0
        context_blocked = False

        for stats in all_stats:
            if stats["trades"] < 5:
                continue
            if stats["win_rate"] < 0.40 or stats["pnl_sum"] < 0:
                penalty_points += 1
            if stats["win_rate"] > 0.60 and stats["pnl_sum"] > 0:
                boost_points += 1

        # Bloqueos fuertes solo cuando ya existe una muestra suficiente.
        if sa_stats["trades"] >= 7 and sa_stats["win_rate"] <= 0.20 and sa_stats["pnl_sum"] < 0:
            context_blocked = True
            penalty_points += 1
        if sh_stats["trades"] >= 7 and sh_stats["win_rate"] <= 0.20 and sh_stats["pnl_sum"] < 0:
            context_blocked = True
            penalty_points += 1

        disabled = False
        if strategy_stats["trades"] >= 7 and strategy_stats["win_rate"] <= 0.30 and strategy_stats["pnl_sum"] < 0:
            disabled = True

        weight_multiplier = min(1.25, max(0.55, 1.0 + 0.06 * boost_points - 0.07 * penalty_points))
        if context_blocked:
            weight_multiplier = min(weight_multiplier, 0.65)

        # Ajuste adicional basado en memorias reforzadas (si están disponibles).
        # Se construye un intento combinando estrategia, activo y hora para
        # capturar el contexto actual.  La utilidad media de las experiencias
        # recuperadas se pondera entre la memoria viva y la histórica.  Un
        # promedio positivo incrementa el peso y uno negativo lo disminuye.
        intent_query = f"{strategy}|{symbol}|{hour}"
        try:
            total_weight_mem = 0.0
            weighted_reward = 0.0
            # Memoria viva
            if self._memory is not None:
                memories_live = self._memory.retrieve(intent_query, k=5)
                if memories_live:
                    avg_live = sum(float(item.experience.get("pnl", 0.0)) for item in memories_live) / len(memories_live)
                    total_weight_mem += 1.0
                    weighted_reward += avg_live * 1.0
            # Memoria histórica
            if self._history_memory is not None:
                # Factor de decaimiento igual que para stats
                live_closed = int(self.state.get("closed_trades", 0) or 0)
                decay_fraction = min(max(live_closed / float(self.history_decay_trades), 0.0), 1.0)
                weight_hist = (1.0 - decay_fraction) * (1.0 - self.min_history_weight) + self.min_history_weight
                memories_hist = self._history_memory.retrieve(intent_query, k=5)
                if memories_hist:
                    avg_hist = sum(float(item.experience.get("pnl", 0.0)) for item in memories_hist) / len(memories_hist)
                    total_weight_mem += weight_hist
                    weighted_reward += avg_hist * weight_hist
            if total_weight_mem > 0.0:
                avg_reward = weighted_reward / total_weight_mem
                if avg_reward > 0:
                    weight_multiplier *= 1.05
                elif avg_reward < 0:
                    weight_multiplier *= 0.95
        except Exception as e:
            print(f" [!] Error consultando memorias reforzadas: {e}")

        return {
            "disabled": disabled,
            "context_blocked": context_blocked,
            "weight_multiplier": round(weight_multiplier, 4),
            "penalty_points": penalty_points,
            "boost_points": boost_points,
            "stats": {
                "strategy": deepcopy(strategy_stats),
                "asset": deepcopy(asset_stats),
                "hour": deepcopy(hour_stats),
                "strategy_asset": deepcopy(sa_stats),
                "strategy_hour": deepcopy(sh_stats),
            },
        }

    def annotate_signal(self, signal: dict, context: dict, base_risk_config: dict) -> dict:
        strategy = str(signal.get("selected_strategy", "none"))
        symbol = str(signal.get("symbol", context.get("symbol", "UNKNOWN")))
        hour = self._extract_hour(context)
        adjustments = self.get_risk_adjustments(strategy, symbol, hour)

        base_size = _safe_float(base_risk_config["risk"].get("default_size_pct", signal.get("size_pct", 0.0)))
        adjusted_size = round(base_size * adjustments["size_multiplier"], 6)
        signal["size_pct"] = adjusted_size
        signal["adaptive_state"] = {
            "scan_hour": hour,
            "weight_multiplier": adjustments["weight_multiplier"],
            "size_multiplier": adjustments["size_multiplier"],
            "disabled": adjustments["disabled"],
            "context_blocked": adjustments["context_blocked"],
            "min_rr_delta": adjustments["min_rr_delta"],
            "min_confidence_delta": adjustments["min_confidence_delta"],
        }
        return signal

    def record_trade(self, log_entry: dict) -> None:
        execution = log_entry.get("execution_result", {}) or {}
        status = str(execution.get("status", "")).lower()
        if status not in {"win", "loss", "breakeven", "time_exit_win", "time_exit_loss"}:
            return

        strategy = str(log_entry.get("strategy") or log_entry.get("signal", {}).get("selected_strategy") or "none")
        symbol = str(log_entry.get("symbol") or log_entry.get("signal", {}).get("symbol") or "UNKNOWN")
        scan_hour = self._extract_hour(log_entry)
        pnl = _safe_float(execution.get("pnl"))
        rr_real = _safe_float(execution.get("rr_real"))

        win_like = status in {"win", "time_exit_win"}
        loss_like = status in {"loss", "time_exit_loss"}
        breakeven = status == "breakeven"

        for bucket, key in (
            ("by_strategy", strategy),
            ("by_asset", symbol),
            ("by_hour", str(scan_hour)),
            ("by_strategy_asset", f"{strategy}|{symbol}"),
            ("by_strategy_hour", f"{strategy}|{scan_hour}"),
        ):
            stats = self.state.setdefault(bucket, {}).setdefault(key, self._fresh_stats())
            stats["trades"] += 1
            stats["wins"] += 1 if win_like else 0
            stats["losses"] += 1 if loss_like else 0
            stats["breakevens"] += 1 if breakeven else 0
            stats["pnl_sum"] = round(_safe_float(stats.get("pnl_sum")) + pnl, 6)
            stats["rr_sum"] = round(_safe_float(stats.get("rr_sum")) + rr_real, 6)
            stats["avg_pnl"] = round(stats["pnl_sum"] / max(stats["trades"], 1), 6)
            stats["avg_rr"] = round(stats["rr_sum"] / max(stats["trades"], 1), 6)
            stats["win_rate"] = round(stats["wins"] / max(stats["trades"], 1), 6)
            stats["last_status"] = status
            stats["last_pnl"] = pnl
            stats["last_rr"] = rr_real

        self.state["closed_trades"] = int(self.state.get("closed_trades", 0)) + 1

        # Registrar en memoria reforzada (si disponible).  El intento
        # describe el contexto para que pueda recuperarse más tarde.  La
        # experiencia almacena el PnL, el RR y el estado general de la
        # operación.  La utilidad inicial se toma igual al PnL, de modo
        # que experiencias ganadoras partan con más peso.
        if self._memory is not None:
            try:
                intent = f"{strategy}|{symbol}|{scan_hour}"
                experience = {
                    "strategy": strategy,
                    "symbol": symbol,
                    "hour": scan_hour,
                    "pnl": pnl,
                    "rr_real": rr_real,
                    "status": status,
                    "timestamp": log_entry.get("current_time"),
                }
                self._memory.store(intent, experience, utility=pnl)
                # Actualizar utilidad de los recuerdos recuperados para este
                # intento.  Esto permite ajustar la memoria con la
                # recompensa real observada.
                recent = self._memory.retrieve(intent, k=3)
                self._memory.update_utility(recent, pnl)
                self._memory.save()
            except Exception as e:
                print(f" [!] Error registrando experiencia en memoria reforzada: {e}")
        self.save()

    def _fresh_stats(self) -> dict:
        return {
            "trades": 0,
            "wins": 0,
            "losses": 0,
            "breakevens": 0,
            "pnl_sum": 0.0,
            "rr_sum": 0.0,
            "avg_pnl": 0.0,
            "avg_rr": 0.0,
            "win_rate": 0.0,
            "last_status": None,
            "last_pnl": 0.0,
            "last_rr": 0.0,
        }

    def _get_stats(self, bucket: str, key: str) -> dict:
        return self._get_stats_from(self.state, bucket, key)

    def _get_stats_from(self, state: dict | None, bucket: str, key: str) -> dict:
        """Returns statistics for a bucket/key from a given state dict."""
        if not state:
            return self._fresh_stats()
        stats = state.get(bucket, {}).get(key)
        if not isinstance(stats, dict):
            return self._fresh_stats()
        base = self._fresh_stats()
        base.update(stats)
        return base

    def _combine_stats(self, bucket: str, key: str) -> dict:
        """
        Combines statistics from live and historical states.  Uses a decaying weight
        for the historical component based on the number of live closed trades.
        Returns a dictionary with aggregated trades, wins, losses, breakevens,
        pnl_sum, rr_sum, avg_pnl, avg_rr, win_rate and last values.  If only
        live or only historical stats are present, returns that.
        """
        live_stats = self._get_stats_from(self.state, bucket, key)
        hist_stats = self._get_stats_from(self.history_state, bucket, key) if self.history_state else self._fresh_stats()
        # If there are no historical trades, just return live
        if not hist_stats or hist_stats["trades"] <= 0:
            return live_stats

        # Compute dynamic weight for historical data: decays as live trades increase
        live_closed = int(self.state.get("closed_trades", 0) or 0)
        # ratio between 0 and 1 depending on live trades
        # if no live trades, weight_hist = 1; after history_decay_trades, weight_hist = min_history_weight
        decay_fraction = min(max(live_closed / float(self.history_decay_trades), 0.0), 1.0)
        weight_hist = (1.0 - decay_fraction) * (1.0 - self.min_history_weight) + self.min_history_weight
        weight_live = 1.0

        def combine(val_live: float, val_hist: float) -> float:
            return (val_live * weight_live + val_hist * weight_hist) / (weight_live + weight_hist)

        combined = {
            "trades": live_stats["trades"] + int(hist_stats["trades"] * weight_hist),
            "wins": live_stats["wins"] + int(hist_stats["wins"] * weight_hist),
            "losses": live_stats["losses"] + int(hist_stats["losses"] * weight_hist),
            "breakevens": live_stats["breakevens"] + int(hist_stats["breakevens"] * weight_hist),
            "pnl_sum": round(live_stats["pnl_sum"] + hist_stats["pnl_sum"] * weight_hist, 6),
            "rr_sum": round(live_stats["rr_sum"] + hist_stats["rr_sum"] * weight_hist, 6),
        }
        trades_denom = max(combined["trades"], 1)
        combined["avg_pnl"] = round(combined["pnl_sum"] / trades_denom, 6)
        combined["avg_rr"] = round(combined["rr_sum"] / trades_denom, 6)
        combined["win_rate"] = round(
            (combined["wins"] / trades_denom) if trades_denom else 0.0,
            6,
        )
        # last values prefer live if available
        combined["last_status"] = live_stats["last_status"] or hist_stats["last_status"]
        combined["last_pnl"] = live_stats["last_pnl"] if live_stats["trades"] > 0 else hist_stats["last_pnl"]
        combined["last_rr"] = live_stats["last_rr"] if live_stats["trades"] > 0 else hist_stats["last_rr"]
        return combined

    def _extract_hour(self, source: dict) -> int:
        candidates = [
            source.get("scan_time"),
            source.get("current_time"),
            ((source.get("adaptive_state") or {}).get("scan_hour") if isinstance(source.get("adaptive_state"), dict) else None),
            source.get("timestamp"),
        ]
        for candidate in candidates:
            if candidate is None:
                continue
            if isinstance(candidate, int):
                return candidate
            try:
                ts = datetime.fromisoformat(str(candidate).replace("Z", "+00:00"))
                return int(ts.hour)
            except Exception:
                continue
        return 0
