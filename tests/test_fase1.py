"""
tests/test_fase1.py
Auto-tests deterministas de la Fase 1 (calendario americano + parseo VIX Spot).
"""

from datetime import date, datetime
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.fetch_spot import parse_cboe_vix_csv
from src.market_calendar import US_EASTERN, get_date_query_banner, get_us_market_status


def run_all_tests() -> None:
    # 1. Dia habil con mercado americano ABIERTO (miercoles 11:30 ET)
    s_open = get_us_market_status(datetime(2026, 12, 9, 11, 30, tzinfo=US_EASTERN))
    assert s_open.is_weekday is True
    assert s_open.is_us_market_open is True
    assert s_open.today_closed_officially is False
    assert s_open.last_expected_close_date == date(2026, 12, 8)
    assert get_date_query_banner(date(2026, 12, 9), s_open) is not None
    assert "todavia no cerro" in get_date_query_banner(date(2026, 12, 9), s_open)
    assert get_date_query_banner(date(2026, 12, 8), s_open) is None

    # 2. Lunes en PRE-MERCADO (08:15 ET) -> ultimo cierre esperado debe ser el viernes
    s_pre = get_us_market_status(datetime(2026, 12, 7, 8, 15, tzinfo=US_EASTERN))
    assert s_pre.is_weekday is True
    assert s_pre.is_us_market_open is False
    assert s_pre.today_closed_officially is False
    assert s_pre.last_expected_close_date == date(2026, 12, 4)
    assert get_date_query_banner(date(2026, 12, 7), s_pre) is not None

    # 3. Dia habil tras cierre oficial (17:00 ET) -> sin cartel para hoy
    s_closed = get_us_market_status(datetime(2026, 12, 9, 17, 0, tzinfo=US_EASTERN))
    assert s_closed.is_us_market_open is False
    assert s_closed.today_closed_officially is True
    assert s_closed.last_expected_close_date == date(2026, 12, 9)
    assert get_date_query_banner(date(2026, 12, 9), s_closed) is None

    # 4. Fin de semana (sabado 14:00 ET) -> ultimo cierre esperado es viernes
    s_weekend = get_us_market_status(datetime(2026, 12, 12, 14, 0, tzinfo=US_EASTERN))
    assert s_weekend.is_weekday is False
    assert s_weekend.last_expected_close_date == date(2026, 12, 11)

    # 5. Fecha futura -> devuelve aviso
    assert get_date_query_banner(date(2026, 12, 15), s_closed) is not None

    # 6. Parseo CSV CBOE, ordenamiento, deduplicacion y filtro de dia abierto
    sample_csv = """DATE,OPEN,HIGH,LOW,CLOSE
12/08/2026,15.10,16.00,14.80,15.50
12/07/2026,14.90,15.20,14.50,15.00
12/08/2026,15.10,16.00,14.80,15.65
12/09/2026,15.70,16.50,15.60,16.20
"""
    df_official = parse_cboe_vix_csv(
        sample_csv,
        max_closed_date=date(2026, 12, 8),
        include_open_day=False,
    )
    assert list(df_official["trade_date"]) == ["2026-12-07", "2026-12-08"]
    assert float(df_official.loc[df_official["trade_date"] == "2026-12-08", "vix_spot"].iloc[0]) == 15.65

    df_with_open = parse_cboe_vix_csv(
        sample_csv,
        max_closed_date=date(2026, 12, 8),
        include_open_day=True,
    )
    assert list(df_with_open["trade_date"]) == ["2026-12-07", "2026-12-08", "2026-12-09"]

    print("[OK] Todos los auto-tests de Fase 1 pasaron correctamente.")


if __name__ == "__main__":
    run_all_tests()