"""
Historical Warmup Script
=======================

Este script permite procesar un archivo de logs históricos (por ejemplo
proveniente del modo ``replay``) y generar un estado adaptativo y una
memoria reforzada inicial para el sistema de trading en vivo.  El
objetivo es poblar ``adaptive_state_replay.json`` y
``reinforced_memory_replay.pkl`` usando los resultados de los trades
simulados en el pasado, para que el motor tenga una base a partir de la
cual adaptar su comportamiento desde el primer día.

Se puede ejecutar de la siguiente manera:

.. code-block:: bash

    python -m app.historical_warmup \
        --log_file replay_simulation_logs.jsonl \
        --state_output adaptive_state_replay.json \
        --memory_output reinforced_memory_replay.pkl \
        --embedding_model all-MiniLM-L6-v2

El script recorre cada línea del archivo JSONL, identifica las
operaciones cerradas (con status ``win``, ``loss``, ``breakeven`` o
``time_exit_*``) y pasa el registro al ``AdaptiveManager.record_trade``
para acumular estadísticas y guardar experiencias en la memoria.

Al finalizar se guardan el estado adaptativo y la memoria en los
archivos especificados.
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Any, Dict

from app.adaptation.manager import AdaptiveManager


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Genera estado adaptativo y memoria desde logs históricos")
    parser.add_argument("--log_file", required=True, help="Ruta al archivo JSONL con logs de simulación")
    parser.add_argument("--state_output", default="adaptive_state_replay.json", help="Archivo de salida para el estado adaptativo")
    parser.add_argument("--memory_output", default="reinforced_memory_replay.pkl", help="Archivo de salida para la memoria reforzada")
    parser.add_argument("--embedding_model", default="all-MiniLM-L6-v2", help="Modelo de sentence-transformers para embeddings")
    return parser.parse_args()


def learn_from_log(log_path: str, state_output: str, memory_output: str, embedding_model: str) -> None:
    """
    Procesa el archivo de log línea por línea y actualiza un ``AdaptiveManager``
    configurado con archivos de salida independientes.  Sólo se tienen en
    cuenta las operaciones que han concluido (win, loss, breakeven o
    time_exit_*).
    """
    manager = AdaptiveManager(
        state_filepath=state_output,
        memory_path=memory_output,
        embedding_model=embedding_model,
        history_state_filepath=None,
        history_memory_path=None,
    )
    # Vaciamos cualquier estado previo
    manager.state = manager._default_state()
    if manager._memory is not None:
        # Reiniciamos la memoria en caso de que existiera un archivo previo
        manager._memory.items = []
    with open(log_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                log_entry: Dict[str, Any] = json.loads(line)
            except Exception:
                continue
            manager.record_trade(log_entry)
    manager.save()
    if manager._memory is not None:
        try:
            manager._memory.save()
        except Exception:
            pass


def main() -> None:
    args = parse_args()
    learn_from_log(args.log_file, args.state_output, args.memory_output, args.embedding_model)
    print(
        f"Aprendizaje histórico completado. Estado guardado en {args.state_output} y memoria en {args.memory_output}"
    )


if __name__ == "__main__":  # pragma: no cover
    main()