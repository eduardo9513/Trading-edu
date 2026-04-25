import os
import time
from datetime import datetime

import pytz
from dotenv import load_dotenv

try:
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger
except Exception:  # pragma: no cover - optional dependency
    BackgroundScheduler = None
    CronTrigger = None

from app.adaptation import AdaptiveManager
from app.config import load_settings
from app.data.market_data import LiveMarketDataProvider
from app.evaluation.daily_review import run_daily_review
from app.execution.alpaca_executor import AlpacaPaperExecutor
from app.features.feature_builder import FeatureBuilder
from app.llm.reasoner import GeminiReasoner
from app.news.news_intelligence import NewsIntelligence
from app.notifications.telegram import TelegramNotifier
from app.orchestrator import TradingOrchestrator
from app.regime.classifier import RegimeClassifier
from app.risk.validator import RiskValidator
from app.scheduler.weekly_scheduler import start_weekly_scheduler
from app.storage.logger import JsonlLogger
from app.strategies.ema_pullback import Ema40PullbackStrategy
from app.strategies.engine import StrategyEngine
from app.strategies.fx_london_breakout import FxLondonBreakoutStrategy
from app.strategies.gap_floor_break import GapFloorBreakPutStrategy
from app.strategies.gap_up_continuation import GapUpContinuationStrategy
from app.strategies.cardona_floor import CardonaFloorStrategy
from app.strategies.cardona_ma_cross import CardonaMACrossStrategy
from app.strategies.cardona_hanger_put import CardonaHangerPutStrategy
from app.strategies.forex_ema_trend import ForexEMATrendStrategy
from app.strategies.forex_mean_reversion import ForexMeanReversionStrategy
from app.strategies.forex_cardona_pullback import ForexCardonaPullbackStrategy
from app.strategies.forex_cardona_floor import ForexCardonaFloorStrategy
from app.strategies.forex_cardona_hanger import ForexCardonaHangerStrategy
from app.strategies.forex_asian_range_breakout import ForexAsianRangeBreakoutStrategy
from app.strategies.forex_session_bias_breakout import ForexSessionBiasBreakoutStrategy
from app.strategies.macd_momentum import MACDMomentumStrategy
from app.strategies.donchian_breakout import DonchianBreakoutStrategy


_ORCHESTRATOR_CACHE = None
_SETTINGS_CACHE = None


def build_orchestrator():
    global _ORCHESTRATOR_CACHE, _SETTINGS_CACHE
    if _ORCHESTRATOR_CACHE is not None and _SETTINGS_CACHE is not None:
        return _ORCHESTRATOR_CACHE, _SETTINGS_CACHE

    load_dotenv()
    settings = load_settings()
    # Se inicializa AdaptiveManager con memoria reforzada para que aprenda de
    # experiencias pasadas.  Si las dependencias opcionales no están
    # instaladas, seguirá funcionando sin la memoria avanzada.
    # Configuración de la adaptación: se permite pasar rutas y pesos de
    # historia vía variables de entorno.  Si no se proporcionan, se
    # utilizan valores por defecto.  Esto permite separar el estado
    # adaptativo en vivo del estado aprendido en replay y fusionarlos
    # gradualmente.
    adaptive_params = {
        "state_filepath": os.getenv("ADAPTIVE_STATE_FILE", "adaptive_state_live.json"),
        "memory_path": os.getenv("ADAPTIVE_MEMORY_FILE", "reinforced_memory_live.pkl"),
        "embedding_model": os.getenv("MEMORY_EMBEDDING_MODEL", "all-MiniLM-L6-v2"),
        "history_state_filepath": os.getenv("HISTORY_STATE_FILE", "adaptive_state_replay.json"),
        "history_memory_path": os.getenv("HISTORY_MEMORY_FILE", "reinforced_memory_replay.pkl"),
        "min_history_weight": float(os.getenv("MIN_HISTORY_WEIGHT", "0.1")),
        "history_decay_trades": int(os.getenv("HISTORY_DECAY_TRADES", "300")),
    }
    adaptive_manager = AdaptiveManager(**adaptive_params)
    strategies = [
        # Estrategias originales
        Ema40PullbackStrategy(),
        GapFloorBreakPutStrategy(),
        GapUpContinuationStrategy(),
        FxLondonBreakoutStrategy(),
        # Nuevas estrategias Cardona
        CardonaFloorStrategy(),
        CardonaMACrossStrategy(),
        CardonaHangerPutStrategy(),
        # Nuevas estrategias de forex
        ForexEMATrendStrategy(),
        ForexMeanReversionStrategy(),
        ForexCardonaPullbackStrategy(),
        ForexCardonaFloorStrategy(),
        ForexCardonaHangerStrategy(),
        ForexAsianRangeBreakoutStrategy(),
        ForexSessionBiasBreakoutStrategy(),
        # Estrategias adicionales (sin horario específico)
        MACDMomentumStrategy(),
        DonchianBreakoutStrategy(),
    ]
    # Configurar el ejecutor combinando Alpaca (para stocks/ETFs) y un flujo
    # manual-ready para CFDs de forex en Deriv.  Deriv MT5/cTrader sí ofrece CFDs,
    # pero su API pública MT5 no permite operar CFDs directamente; por eso el
    # sistema prepara la señal y la deja lista para ejecutar manualmente en la
    # plataforma CFD.
    from app.execution.multi_executor import MultiExecutor  # import local
    from app.execution.deriv_cfd_executor import DerivCFDExecutor  # import local
    default_exec = AlpacaPaperExecutor()
    forex_exec = DerivCFDExecutor()
    multi_exec = MultiExecutor(default_executor=default_exec, executors={"forex": forex_exec})

    orchestrator = TradingOrchestrator(
        data_provider=LiveMarketDataProvider(),
        feature_builder=FeatureBuilder(),
        regime_classifier=RegimeClassifier(),
        strategy_engine=StrategyEngine(strategies, adaptive_manager=adaptive_manager),
        llm_reasoner=GeminiReasoner(api_key=os.getenv("GEMINI_API_KEY")),
        risk_validator=RiskValidator(),
        notifier=TelegramNotifier(),
        executor=multi_exec,
        logger=JsonlLogger(),
        risk_config=settings["risk"],
        news_module=NewsIntelligence(),
        adaptive_manager=adaptive_manager,
    )
    _ORCHESTRATOR_CACHE = orchestrator
    _SETTINGS_CACHE = settings
    return orchestrator, settings


def monitor_open_positions_job():
    orchestrator, _ = build_orchestrator()
    result = orchestrator.monitor_open_positions()
    checked = result.get("checked", 0)
    closed = result.get("closed", []) or []
    if checked or closed:
        print(f"[⛳] Monitor live: revisadas {checked} posiciones | cerradas {len(closed)}")
        for trade in closed:
            print(
                f"   └ {trade.get('symbol')}: {trade.get('status')} | {trade.get('exit_reason')} | "
                f"PnL {trade.get('pnl')} | RR {trade.get('rr_real')}"
            )


def escaneo_programado(tipos_permitidos: list, descripcion: str):
    orchestrator, settings = build_orchestrator()
    print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Iniciando: {descripcion}")
    print("-" * 50)
    orchestrator.monitor_open_positions()
    for item in settings["assets"]["assets"]:
        if item["asset_type"] in tipos_permitidos:
            try:
                result = orchestrator.run_for_symbol(item["symbol"], item["asset_type"])
                signal = (result or {}).get("signal")
                execution = (result or {}).get("execution_result") or {}
                if signal:
                    print(
                        f"[>] Procesado {item['symbol']} -> Decisión: {signal['decision']} | "
                        f"Ejecución: {execution.get('status', 'n/a')}"
                    )
                else:
                    status = execution.get("status", "sin_senal")
                    reason = execution.get("reason", "")
                    latest = execution.get("latest_snapshot_time", "")
                    extra = f" | {reason}" if reason else ""
                    if latest:
                        extra += f" | último dato: {latest}"
                    print(f"[>] Procesado {item['symbol']} -> {status}{extra}")
            except Exception as e:
                print(f"[X] Error procesando {item['symbol']}: {e}")
    orchestrator.monitor_open_positions()
    print("-" * 50)


def main():
    if BackgroundScheduler is None or CronTrigger is None:
        raise RuntimeError("Falta instalar apscheduler. Ejecuta: pip install apscheduler")

    print("🤖 MOTOR DE TRADING AUTÓNOMO INICIADO 🤖")
    print("El sistema usará internamente la hora de Nueva York.")
    ny_tz = pytz.timezone("America/New_York")
    scheduler = BackgroundScheduler(timezone=ny_tz)
    start_weekly_scheduler()

    # Programación del monitor de posiciones: se ejecuta cada 5 minutos de lunes a viernes
    scheduler.add_job(
        monitor_open_positions_job,
        CronTrigger(day_of_week="mon-fri", hour="3-16", minute="*/5"),
        name="Monitor posiciones Alpaca",
    )
    # Escaneos de forex/commodities: sólo se realizan de lunes a viernes para evitar ejecuciones en fines de semana
    scheduler.add_job(
        escaneo_programado,
        CronTrigger(day_of_week="mon-fri", hour=3, minute=0),
        args=[["forex", "commodity"], "Apertura Londres"],
    )
    scheduler.add_job(
        escaneo_programado,
        CronTrigger(day_of_week="mon-fri", hour=8, minute=30),
        args=[["forex", "commodity"], "Apertura NY / Overlap"],
    )
    # Escaneos de acciones y ETFs: sólo lunes a viernes durante la sesión regular
    scheduler.add_job(
        escaneo_programado,
        CronTrigger(day_of_week="mon-fri", hour=10, minute=0),
        args=[["stock", "etf"], "Escaneo 10:00 AM"],
    )
    scheduler.add_job(
        escaneo_programado,
        CronTrigger(day_of_week="mon-fri", hour=11, minute=0),
        args=[["stock", "etf"], "Escaneo 11:00 AM"],
    )
    scheduler.add_job(
        escaneo_programado,
        CronTrigger(day_of_week="mon-fri", hour=12, minute=0),
        args=[["stock", "etf"], "Escaneo mediodía"],
    )
    scheduler.add_job(
        escaneo_programado,
        CronTrigger(day_of_week="mon-fri", hour=13, minute=0),
        args=[["stock", "etf"], "Escaneo 1:00 PM"],
    )
    scheduler.add_job(
        escaneo_programado,
        CronTrigger(day_of_week="mon-fri", hour=14, minute=0),
        args=[["stock", "etf"], "Escaneo 2:00 PM"],
    )
    # Reporte de cierre diario de lunes a viernes
    scheduler.add_job(
        run_daily_review,
        CronTrigger(day_of_week="mon-fri", hour=16, minute=15),
        name="Reporte Cierre Diario",
    )
    scheduler.start()

    try:
        while True:
            time.sleep(1)
    except (KeyboardInterrupt, SystemExit):
        print("\n[!] Apagando el sistema de forma segura...")
        scheduler.shutdown()


if __name__ == "__main__":
    main()
