CAMBIOS APLICADOS EN ESTA ENTREGA
================================

1. Replay / simulación
- El replay ya no intenta forzar 15m para periodos históricos viejos.
- Ahora elige 15m / 1h / 1d según antigüedad y rango.
- Si 15m falla, hace fallback automático a 1h y luego a 1d.
- El rango por defecto del replay ahora es 2025-01-01 a 2025-06-30.
- El reporte final advierte cuántos símbolos usaron datos sintéticos.

2. Programa principal en vivo
- El ejecutor Alpaca ahora registra posiciones abiertas en un estado local.
- Monitorea posiciones abiertas y puede cerrarlas por:
  * stop_hit
  * target_hit
  * time_exit
- Reconciliación básica de fills:
  * entrada: espera filled_avg_price del broker
  * salida: espera filled_avg_price del broker
- Si el broker ya no muestra una posición que el estado local creía abierta, se cierra con marca "position_missing_on_broker" para revisión manual.
- Cada trade cerrado guarda:
  * status
  * entry_price
  * exit_price
  * pnl
  * pnl_pct
  * rr_real
  * exit_reason
- Los cierres reales alimentan AdaptiveManager para ajustar score / min_rr / min_confidence / size_pct.

3. Scheduler en vivo
- Se agregó un job cada 5 minutos para monitorear posiciones abiertas.
- También se monitorean posiciones antes y después de cada escaneo.

4. Restricciones reales
- El ejecutor Alpaca live quedó habilitado para stock y etf.
- Forex y commodity siguen siendo análisis/replay; Alpaca no quedó habilitado aquí para esos activos.

5. Memoria reforzada y aprendizaje adaptativo
- Se agregó un módulo de memoria reforzada (`app/memory/reinforced_memory.py`) inspirado en el artículo MemRL【157545773501523†L123-L146】.  Cada experiencia almacena un intento, un registro de la operación y una utilidad asociada al pnl.  La recuperación combina similitud semántica y utilidad para sugerir los recuerdos más relevantes.
- El `AdaptiveManager` ahora puede inicializar y usar esta memoria.  Cada trade cerrado se registra en la memoria junto con su pnl y rr.  Al ajustar el peso de una estrategia, el manager consulta la memoria para calcular el promedio de pnl de experiencias similares y aplica un ajuste adicional al `weight_multiplier`.  Experiencias con pnl positivo incrementan el peso y las negativas lo reducen ligeramente.
- La memoria se guarda en `reinforced_memory.pkl`.  Se puede configurar el modelo de embeddings mediante la variable de entorno `MEMORY_EMBEDDING_MODEL` (por defecto `all-MiniLM-L6-v2`).  Si no se instalan `sentence-transformers` y `faiss-cpu`, la implementación utiliza un vectorizador TF‑IDF.

6. Nuevas estrategias Cardona y Forex
- Se implementaron varias estrategias inspiradas en Alejandro Cardona:
  * **CardonaFloorStrategy**: rebotes en pisos fuertes (EMA100/EMA40) con confirmación de martillo o vela verde fuerte y volumen alto.
  * **CardonaMACrossStrategy**: cruce alcista de EMA20 sobre EMA40 con confirmación intradiaria.
  * **CardonaHangerPutStrategy**: patrón hanger bajista【637162031226555†L0-L24】 con volumen alto y tendencia bajista para comprar puts.
- Se añadieron estrategias de forex basadas en tendencias y reversión a la media:
  * **ForexEMATrendStrategy**: opera con el cruce EMA20/EMA40 en 1h y confirma con tendencia y VWAP en 15m, generando señales de compra o venta según el sesgo.
  * **ForexMeanReversionStrategy**: detecta sobrecompra o sobreventa mediante RSI de 15m y busca reversión hacia la media con confirmaciones de VWAP y volumen.
- Todas las nuevas estrategias están disponibles en `app/strategies` y son cargadas automáticamente en `app/main.py`.

7. Requisitos adicionales
- Para usar la memoria reforzada se añadieron dependencias opcionales: `sentence-transformers`, `faiss-cpu`, `scikit-learn` y `numpy` en `app/requirements.txt`.

PRUEBAS HECHAS EN ESTE ENTORNO
==============================
- python -m compileall app
- python -m app.replay.replay_engine
- prueba offline del monitor Alpaca con apertura/cierre simulado
- build_orchestrator() y monitor_open_positions_job() importan sin romper

LIMITACIÓN DE ESTA VALIDACIÓN
=============================
No se pudo validar conexión real a Alpaca / Telegram / Yahoo desde este entorno porque aquí no hay tus credenciales activas ni dependencia alpaca-py instalada.
En tu PC sí debes probarlo con tu .env real.

NUEVAS MEJORAS DE LA VERSIÓN FINAL
==================================
Además de las correcciones y estrategias añadidas previamente, esta versión incorpora
las siguientes funcionalidades avanzadas:

* **Memoria histórica separada y peso dinámico**: el `AdaptiveManager` puede
  cargar un estado adaptativo y una memoria reforzada provenientes del modo
  replay (por defecto `adaptive_state_replay.json` y
  `reinforced_memory_replay.pkl`).  Dichos datos se combinan con el estado
  en vivo usando un peso que decae conforme se acumulan trades reales.  Durante
  los primeros 300 trades reales la información histórica tiene un mayor
  impacto, luego su influencia se reduce hasta un mínimo del 10 %.  Estos
  parámetros se pueden ajustar con las variables de entorno
  `MIN_HISTORY_WEIGHT` y `HISTORY_DECAY_TRADES`.

* **Script de warm‑up histórico**: se añadió el módulo `app/historical_warmup.py` para
  procesar archivos de logs JSONL generados por el modo replay y crear
  automáticamente un estado adaptativo y una memoria inicial para el modo vivo.
  Este script recorre cada operación cerrada del histórico y la registra en la
  memoria reforzada y en las estadísticas adaptativas.  Úsalo para
  alimentar el sistema con 2–3 años de datos simulados antes de operar en
  vivo.

* **Multi‑ejecutor preparado para CFDs de Forex en Deriv**: se añadió un
  ejecutor `OandaExecutor` que permite enviar órdenes de mercado a la API
  REST de Deriv CFDs.  El contenedor `MultiExecutor` ahora detecta si existen
  credenciales (`Deriv CFDs_API_KEY` y `Deriv CFDs_ACCOUNT_ID`) y, de ser así,
  utiliza `OandaExecutor` para las señales de divisas; en caso contrario
  recurre a `ForexDemoExecutor`.  Así el sistema puede operar acciones
  y ETFs a través de Alpaca y, simultáneamente, operar pares de divisas
  reales o en demo a través de Deriv CFDs, generando alertas y registros
  correspondientes【215930268187465†L65-L83】【18370383753189†L221-L244】.


VERSIÓN CFD DERIV
=================
- El flujo de forex ya no intenta operar con OANDA ni con contratos tipo Rise/Fall.
- Se añadió `DerivCFDExecutor`, que deja la operación CFD lista para ejecución manual en Deriv MT5/cTrader.
- Las estrategias de forex se adaptaron a lógica CFD con acciones LONG/SHORT y stop/targets reales.
- Se añadieron nuevas estrategias: `forex_cardona_pullback_cfd`, `forex_cardona_floor_cfd`, `forex_cardona_hanger_cfd`, `forex_asian_range_breakout_cfd` y `forex_session_bias_breakout_cfd`.
- Las estrategias equity tipo call/put ya no se aplican a forex para evitar mensajes incoherentes.
