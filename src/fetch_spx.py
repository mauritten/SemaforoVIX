"""
src/fetch_spx.py
Descarga publica y normalizacion del cierre diario oficial del S&P 500 (SPX / ^GSPC).
Cascada gratuita sin API keys: Yahoo Finance chart JSON v8 -> Stooq CSV.
"""

from datetime import date, datetime, timedelta
from io import StringIO
import pandas as pd
import requests

from src.market_calendar import US_EASTERN, get_us_market_status

YAHOO_SPX_URL = "https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC"
STOOQ_SPX_URL = "https://stooq.com/q/d/l/?s=^spx&i=d"
DEFAULT_TIMEOUT_SEC = 15

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/csv,text/plain,*/*",
}


def parse_yahoo_chart_json(
    payload: dict,
    max_closed_date: date | None = None,
    include_open_day: bool = False,
) -> pd.DataFrame:
    """Parsea la respuesta JSON v8 de Yahoo Finance (^GSPC) en cierres diarios oficiales."""
    chart = payload.get("chart", {})
    results = chart.get("result") or []
    if not results:
        raise ValueError("Respuesta JSON de Yahoo Finance sin datos en chart.result.")

    res = results[0]
    timestamps = res.get("timestamp") or []
    quote_list = (res.get("indicators") or {}).get("quote") or []
    if not timestamps or not quote_list:
        raise ValueError("Respuesta JSON de Yahoo Finance sin timestamps o cierres.")

    closes = quote_list[0].get("close") or []
    rows: list[tuple[str, float]] = []
    for ts, close_val in zip(timestamps, closes):
        if ts is None or close_val is None:
            continue
        dt_et = datetime.fromtimestamp(int(ts), tz=US_EASTERN)
        rows.append((dt_et.date().isoformat(), float(close_val)))

    if not rows:
        return pd.DataFrame(columns=["trade_date", "spx_close", "source"])

    out = pd.DataFrame(rows, columns=["trade_date", "spx_close"])
    if not include_open_day and max_closed_date is not None:
        out = out[out["trade_date"] <= max_closed_date.isoformat()].copy()

    out = (
        out.sort_values("trade_date")
        .drop_duplicates(subset=["trade_date"], keep="last")
        .reset_index(drop=True)
    )
    out["source"] = "yahoo_v8"
    return out[["trade_date", "spx_close", "source"]]


def parse_stooq_csv(
    csv_text: str,
    max_closed_date: date | None = None,
    include_open_day: bool = False,
) -> pd.DataFrame:
    """Parsea el CSV diario de Stooq (^spx) en cierres diarios oficiales."""
    df = pd.read_csv(StringIO(csv_text))
    df.columns = [str(col).strip().upper() for col in df.columns]
    if not {"DATE", "CLOSE"}.issubset(df.columns):
        raise ValueError("Columnas DATE/CLOSE faltantes en CSV de Stooq.")

    dt = pd.to_datetime(df["DATE"], errors="coerce")
    out = pd.DataFrame(
        {
            "trade_date_dt": dt,
            "spx_close": pd.to_numeric(df["CLOSE"], errors="coerce"),
        }
    ).dropna()
    out["trade_date"] = out["trade_date_dt"].dt.strftime("%Y-%m-%d")

    if not include_open_day and max_closed_date is not None:
        out = out[out["trade_date"] <= max_closed_date.isoformat()].copy()

    out = (
        out.sort_values("trade_date")
        .drop_duplicates(subset=["trade_date"], keep="last")
        .reset_index(drop=True)
    )
    out["source"] = "stooq_csv"
    return out[["trade_date", "spx_close", "source"]]


def fetch_spx_daily(
    lookback_calendar_days: int | None = 500,
    include_open_day: bool = False,
    timeout: int = DEFAULT_TIMEOUT_SEC,
) -> pd.DataFrame:
    """
    Descarga la serie diaria oficial del S&P 500 (SPX) respetando el horario de cierre EE. UU.
    Prioriza Yahoo Finance v8 JSON y usa Stooq CSV como respaldo automatico.
    """
    market_status = get_us_market_status()
    max_closed = market_status.last_expected_close_date
    errors: list[str] = []

    df = pd.DataFrame(columns=["trade_date", "spx_close", "source"])

    # Fuente 1: Yahoo Finance v8 JSON
    try:
        params = {"interval": "1d", "range": "5y" if lookback_calendar_days is None else "2y"}
        resp = requests.get(YAHOO_SPX_URL, params=params, headers=DEFAULT_HEADERS, timeout=timeout)
        resp.raise_for_status()
        df = parse_yahoo_chart_json(
            payload=resp.json(),
            max_closed_date=max_closed,
            include_open_day=include_open_day,
        )
    except Exception as exc:
        errors.append(f"Yahoo v8: {exc}")

    # Fuente 2 (respaldo): Stooq CSV
    if df.empty:
        try:
            resp = requests.get(STOOQ_SPX_URL, headers=DEFAULT_HEADERS, timeout=timeout)
            resp.raise_for_status()
            df = parse_stooq_csv(
                csv_text=resp.text,
                max_closed_date=max_closed,
                include_open_day=include_open_day,
            )
        except Exception as exc:
            errors.append(f"Stooq: {exc}")

    if df.empty:
        raise RuntimeError("No se pudo descargar S&P 500 (SPX): " + " | ".join(errors))

    if lookback_calendar_days is not None:
        min_date = (market_status.today_et - timedelta(days=lookback_calendar_days)).isoformat()
        df = df[df["trade_date"] >= min_date].reset_index(drop=True)

    return df