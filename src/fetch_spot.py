"""
src/fetch_spot.py
Descarga y normalizacion de la serie diaria oficial de VIX Spot desde CBOE.
"""

from datetime import date, timedelta
from io import StringIO
import pandas as pd
import requests

from src.market_calendar import get_us_market_status

CBOE_VIX_CSV_URL = "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"
DEFAULT_TIMEOUT_SEC = 20


def parse_cboe_vix_csv(
    csv_text: str,
    max_closed_date: date | None = None,
    include_open_day: bool = False,
) -> pd.DataFrame:
    """
    Parsea el CSV oficial de CBOE a un DataFrame limpio ordenado por fecha ISO (YYYY-MM-DD).
    Si include_open_day=False y se provee max_closed_date, descarta filas posteriores
    al ultimo cierre oficial esperado.
    """
    df = pd.read_csv(StringIO(csv_text))
    df.columns = [str(col).strip().upper() for col in df.columns]

    required = {"DATE", "CLOSE"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Columnas faltantes en el CSV de CBOE: {sorted(missing)}")

    try:
        parsed_dates = pd.to_datetime(df["DATE"], format="mixed", errors="coerce")
    except TypeError:
        parsed_dates = pd.to_datetime(df["DATE"], errors="coerce")

    out = pd.DataFrame(
        {
            "trade_date_dt": parsed_dates,
            "open": pd.to_numeric(df["OPEN"], errors="coerce") if "OPEN" in df.columns else pd.NA,
            "high": pd.to_numeric(df["HIGH"], errors="coerce") if "HIGH" in df.columns else pd.NA,
            "low": pd.to_numeric(df["LOW"], errors="coerce") if "LOW" in df.columns else pd.NA,
            "vix_spot": pd.to_numeric(df["CLOSE"], errors="coerce"),
        }
    )

    out = out.dropna(subset=["trade_date_dt", "vix_spot"]).copy()
    out["trade_date"] = out["trade_date_dt"].dt.strftime("%Y-%m-%d")

    if not include_open_day and max_closed_date is not None:
        cutoff_iso = max_closed_date.isoformat()
        out = out[out["trade_date"] <= cutoff_iso].copy()

    out = (
        out.sort_values("trade_date")
        .drop_duplicates(subset=["trade_date"], keep="last")
        .reset_index(drop=True)
    )
    out["source"] = "cboe_csv"

    return out[["trade_date", "open", "high", "low", "vix_spot", "source"]]


def fetch_vix_spot_cboe(
    lookback_calendar_days: int | None = 500,
    include_open_day: bool = False,
    timeout: int = DEFAULT_TIMEOUT_SEC,
) -> pd.DataFrame:
    """
    Descarga la serie diaria oficial de VIX Spot desde CBOE.
    lookback_calendar_days=500 cubre sobradamente 1 ano bursatil (252 sesiones) + holgura.
    Usar None para obtener todo el historico desde 1990.
    """
    headers = {
        "User-Agent": "SemaforoVIX/1.0 (+https://github.com)",
        "Accept": "text/csv,text/plain,*/*",
    }
    response = requests.get(CBOE_VIX_CSV_URL, headers=headers, timeout=timeout)
    response.raise_for_status()

    market_status = get_us_market_status()
    df = parse_cboe_vix_csv(
        csv_text=response.text,
        max_closed_date=market_status.last_expected_close_date,
        include_open_day=include_open_day,
    )

    if lookback_calendar_days is not None and not df.empty:
        min_date = (market_status.today_et - timedelta(days=lookback_calendar_days)).isoformat()
        df = df[df["trade_date"] >= min_date].reset_index(drop=True)

    return df