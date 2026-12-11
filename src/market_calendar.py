"""
src/market_calendar.py
Reglas de horario del mercado estadounidense (America/New_York) para el VIX Spot.
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    US_EASTERN = ZoneInfo("America/New_York")
except ZoneInfoNotFoundError as exc:
    raise RuntimeError(
        "No se encontro la base de zonas horarias 'America/New_York'. "
        "En Windows, instala el paquete ejecutando: pip install tzdata"
    ) from exc

US_MARKET_OPEN = time(9, 30)       # Apertura regular bolsa EE. UU. (ET)
VIX_OFFICIAL_CLOSE = time(16, 15)  # Cierre oficial del calculo diario de VIX Spot (ET)
OFFICIAL_DATA_CUTOFF = time(16, 30)  # Margen de consolidacion tras el cierre (ET)


@dataclass(frozen=True)
class MarketSessionStatus:
    now_et: datetime
    today_et: date
    is_weekday: bool
    is_us_market_open: bool
    today_closed_officially: bool
    last_expected_close_date: date
    status_label: str
    intraday_banner: str | None


def previous_weekday(ref_date: date) -> date:
    """Devuelve el dia habil (lunes-viernes) inmediatamente anterior a ref_date."""
    d = ref_date - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def get_us_market_status(now: datetime | None = None) -> MarketSessionStatus:
    """
    Evalua el estado actual de la sesion americana en horario ET.
    Si 'now' se pasa en tests, permite simular cualquier dia y hora exacta.
    """
    if now is None:
        now_et = datetime.now(US_EASTERN)
    elif now.tzinfo is None:
        now_et = now.replace(tzinfo=US_EASTERN)
    else:
        now_et = now.astimezone(US_EASTERN)

    today_et = now_et.date()
    current_time = now_et.time()
    is_weekday = today_et.weekday() < 5
    is_us_market_open = is_weekday and (US_MARKET_OPEN <= current_time < VIX_OFFICIAL_CLOSE)
    today_closed_officially = is_weekday and (current_time >= OFFICIAL_DATA_CUTOFF)

    if today_closed_officially:
        last_expected_close = today_et
        status_label = "CERRADO (sesion de hoy finalizada)"
        banner = None
    elif not is_weekday:
        last_expected_close = previous_weekday(today_et)
        status_label = "FIN DE SEMANA (mercado cerrado)"
        banner = None
    else:
        last_expected_close = previous_weekday(today_et)
        hora_str = now_et.strftime("%H:%M")
        if is_us_market_open:
            status_label = "ABIERTO (horario regular EE. UU.)"
            banner = (
                f"[AVISO] El valor del dia ({today_et.isoformat()}) todavia no cerro: "
                f"el mercado americano sigue abierto ({hora_str} ET; cierre oficial VIX: 16:15 ET). "
                f"Se muestra el ultimo cierre oficial disponible ({last_expected_close.isoformat()})."
            )
        elif current_time < US_MARKET_OPEN:
            status_label = "PRE-MERCADO (sesion de hoy aun no abre)"
            banner = (
                f"[AVISO] El valor del dia ({today_et.isoformat()}) todavia no cerro: "
                f"el mercado americano esta en pre-mercado ({hora_str} ET; apertura: 09:30 ET). "
                f"Se muestra el ultimo cierre oficial disponible ({last_expected_close.isoformat()})."
            )
        else:
            status_label = "CIERRE EN CONSOLIDACION (16:15 - 16:30 ET)"
            banner = (
                f"[AVISO] La sesion de hoy ({today_et.isoformat()}) acaba de cerrar a las 16:15 ET "
                f"({hora_str} ET), pero el archivo oficial puede tardar unos minutos en publicarse."
            )

    return MarketSessionStatus(
        now_et=now_et,
        today_et=today_et,
        is_weekday=is_weekday,
        is_us_market_open=is_us_market_open,
        today_closed_officially=today_closed_officially,
        last_expected_close_date=last_expected_close,
        status_label=status_label,
        intraday_banner=banner,
    )


def get_date_query_banner(requested_date: date, status: MarketSessionStatus) -> str | None:
    """
    Devuelve el texto del cartel informativo si el usuario consulta una fecha
    que todavia no ha cerrado oficialmente en el mercado americano o es futura.
    """
    if requested_date > status.today_et:
        return (
            f"[AVISO] La fecha consultada ({requested_date.isoformat()}) es futura "
            f"respecto a la fecha actual en Nueva York ({status.today_et.isoformat()})."
        )
    if requested_date == status.today_et and status.intraday_banner is not None:
        return status.intraday_banner
    return None