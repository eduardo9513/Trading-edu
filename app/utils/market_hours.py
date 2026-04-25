"""
Utilidades de horario de mercado y validación de frescura de datos.

Este módulo centraliza la lógica relacionada con los horarios de negociación
para distintos tipos de activos (acciones, ETFs, forex, etc.) y la
verificación de que los datos de mercado no estén desactualizados.

La lógica de sesión para acciones/ETFs se basa en el horario regular de
la Bolsa de Nueva York (NYSE): de 9:30 AM a 4:00 PM hora de Nueva York,
de lunes a viernes. Para forex se considera el mercado 24 horas
durante 5 días (abre el domingo a las 5:00 PM hora de Nueva York y
cierra el viernes a las 5:00 PM hora de Nueva York). Otros activos se
tratan como abiertos por defecto, salvo que se añadan reglas
específicas.

También se incluyen funciones para determinar si el timestamp de un
snapshot de mercado está demasiado desfasado respecto a la hora
actual. Por ejemplo, durante el horario de mercado de acciones se
espera que las velas de 5m/15m no estén más de unos minutos atrasadas.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

import pytz


NY_TZ = pytz.timezone("America/New_York")


def is_asset_session_open(asset_type: str, now: Optional[datetime] = None) -> bool:
    """Determina si el mercado está abierto para el tipo de activo dado.

    Args:
        asset_type: Tipo de activo (e.g. "stock", "etf", "forex", "commodity").
        now: Momento actual como ``datetime`` con zona horaria. Si no se
            proporciona, se utilizará la hora actual en Nueva York.

    Returns:
        ``True`` si el mercado para ese activo está abierto; de lo contrario ``False``.

    """
    asset = (asset_type or "").strip().lower()
    current_time = now or datetime.now(NY_TZ)
    weekday = current_time.weekday()  # lunes=0, domingo=6

    # Horario para acciones/ETFs: lunes a viernes 9:30–16:00 NY
    if asset in {"stock", "etf"}:
        # fin de semana
        if weekday >= 5:
            return False
        market_open = current_time.replace(hour=9, minute=30, second=0, microsecond=0)
        market_close = current_time.replace(hour=16, minute=0, second=0, microsecond=0)
        return market_open <= current_time <= market_close

    # Horario para forex: 24h desde domingo 17:00 hasta viernes 17:00 NY
    if asset == "forex":
        # sábado completo: cerrado
        if weekday == 5:
            return False
        # domingo antes de apertura (17:00 NY): cerrado
        if weekday == 6:
            sunday_open = current_time.replace(hour=17, minute=0, second=0, microsecond=0)
            return current_time >= sunday_open
        # viernes después de cierre (17:00 NY): cerrado
        if weekday == 4:
            friday_close = current_time.replace(hour=17, minute=0, second=0, microsecond=0)
            return current_time <= friday_close
        return True

    # Commodities u otros: de momento se tratan como abiertos 24/5
    # Si se requiere lógica específica, se puede extender aquí.
    return True


def is_stale_market_timestamp(
    timestamp_iso: str,
    asset_type: str,
    now: Optional[datetime] = None,
    max_delay_minutes: int = 60,
) -> bool:
    """Comprueba si el timestamp de un snapshot está demasiado atrasado.

    Args:
        timestamp_iso: Marca de tiempo ISO (UTC) proveniente del snapshot
            de mercado (por ejemplo "2026-03-28T14:45:00Z").
        asset_type: Tipo de activo para aplicar distintos márgenes de
            tolerancia (acciones vs forex). Actualmente todos usan el mismo
            margen.
        now: Momento actual. Si no se proporciona, se tomará la hora en
            Nueva York.
        max_delay_minutes: Límite máximo de minutos de retraso permitido.

    Returns:
        ``True`` si el dato está considerado desactualizado; ``False`` si
        es reciente.

    """
    if not timestamp_iso:
        return True
    try:
        # Parsear timestamp en UTC
        ts = datetime.strptime(timestamp_iso, "%Y-%m-%dT%H:%M:%SZ")
        ts = ts.replace(tzinfo=pytz.UTC)
    except Exception:
        return True
    current_time = now or datetime.now(NY_TZ)
    # Convertir timestamp a zona de Nueva York para comparar
    ts_ny = ts.astimezone(NY_TZ)
    delay = current_time - ts_ny
    # Si el timestamp es futuro (negativo), es sospechoso pero no se
    # considera desactualizado aún; tratamos la demora negativa como 0.
    if delay.total_seconds() < 0:
        return False
    return delay > timedelta(minutes=max_delay_minutes)


def parse_iso_to_ny(timestamp_iso: str) -> datetime:
    """Convierte un timestamp ISO UTC a un ``datetime`` en Nueva York.

    Si la cadena no puede parsearse, devuelve la hora actual en Nueva York.
    """
    try:
        ts = datetime.strptime(timestamp_iso, "%Y-%m-%dT%H:%M:%SZ")
        ts = ts.replace(tzinfo=pytz.UTC)
        return ts.astimezone(NY_TZ)
    except Exception:
        return datetime.now(NY_TZ)