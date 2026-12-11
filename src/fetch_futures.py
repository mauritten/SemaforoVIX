"""
src/fetch_futures.py
Ingesta publica de la estructura temporal de futuros VIX desde volchart.io.
"""

from datetime import date, timedelta
import time
from typing import Any
import pandas as pd
import requests

from src.market_calendar import get_us_market_status
from src.vix_30d import build_contracts_from_payload, interpolate_vix_30d_details

VOLCHART_HISTORICAL_URL = "https://volchart.io/ajax_historical"
DEFAULT_TIMEOUT_SEC = 12

VOLCHART_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Referer": "https://volchart.io/",
    "X-Requested-With": "XMLHttpRequest",
}


def fetch_volchart_payload(
    trade_date_str: str,
    session: requests.Session | None = None,
    timeout: int = DEFAULT_TIMEOUT_SEC,
    max_retries: int = 2,
) -> list[Any] | None:
    """
    Consulta volchart.io para una fecha YYYY-MM-DD.
    Devuelve la lista [first_month, p1, p2, ...] si hay al menos 2 precios validos, o None si no hay sesion.
    """
    client = session if session is not None else requests.Session()
    last_exc: Exception | None = None

    for attempt in range(max_retries + 1):
        try:
            params = {"n1": trade_date_str, "_": str(int(time.time() * 1000))}
            resp = client.get(
                VOLCHART_HISTORICAL_URL,
                params=params,
                headers=VOLCHART_HEADERS,
                timeout=timeout,
            )
            resp.raise_for_status()
            data = resp.json()

            if isinstance(data, list) and len(data) >= 3:
                valid_prices = [float(x) for x in data[1:] if x is not None and float(x) > 0]
                if len(valid_prices) >= 2:
                    return data
            return None
        except (requests.RequestException, ValueError) as exc:
            last_exc = exc
            if attempt < max_retries:
                time.sleep(0.5 * (attempt + 1))

    raise RuntimeError(f"Fallo descargando futuros VIX para {trade_date_str}: {last_exc}") from last_exc


def fetch_vix_futures_day(
    trade_date_str: str,
    session: requests.Session | None = None,
) -> dict[str, Any] | None:
    """
    Descarga un dia concreto desde volchart.io y construye la curva completa + VIX 30D sintetico.
    """
    payload = fetch_volchart_payload(trade_date_str=trade_date_str, session=session)
    if payload is None:
        return None

    contracts = build_contracts_from_payload(trade_date_str, payload)
    if not contracts:
        return None

    details = interpolate_vix_30d_details(contracts)
    if details is None:
        return None

    prices: list[float | None] = [float(x) for x in payload[1:10]]
    while len(prices) < 9:
        prices.append(None)

    return {
        "trade_date": trade_date_str,
        "first_month": int(payload[0]),
        "m1": prices[0],
        "m2": prices[1],
        "m3": prices[2],
        "m4": prices[3],
        "m5": prices[4],
        "m6": prices[5],
        "m7": prices[6],
        "m8": prices[7],
        "m9": prices[8],
        "dte_m1": contracts[0]["days_to_expiry"],
        "dte_m2": contracts[1]["days_to_expiry"] if len(contracts) > 1 else None,
        "vix_30d_synthetic": details["vix_30d_synthetic"],
        "interp_method": details["method"],
        "interp_details": details,
        "contracts": contracts,
        "source": "volchart_io",
    }


def fetch_vix_futures_recent(
    n_sessions: int = 5,
    include_open_day: bool = False,
    pause_sec: float = 0.15,
) -> pd.DataFrame:
    """
    Descarga las ultimas 'n_sessions' sesiones habiles disponibles desde volchart.io,
    respetando por defecto el ultimo cierre oficial del mercado americano.
    """
    status = get_us_market_status()
    end_date = status.today_et if include_open_day else status.last_expected_close_date

    # Recorremos dias habiles hacia atras hasta reunir n_sessions sesiones validas
    records: list[dict[str, Any]] = []
    cursor = end_date
    checked = 0
    max_checks = n_sessions * 3 + 5
    session = requests.Session()

    while len(records) < n_sessions and checked < max_checks:
        if cursor.weekday() < 5:
            checked += 1
            d_str = cursor.isoformat()
            rec = fetch_vix_futures_day(d_str, session=session)
            if rec is not None:
                records.append(rec)
            time.sleep(pause_sec)
        cursor -= timedelta(days=1)

    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records).sort_values("trade_date").reset_index(drop=True)
    return df