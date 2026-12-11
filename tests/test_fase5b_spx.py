"""
tests/test_fase5b_spx.py
Auto-tests deterministas de la Fase 5B (ingesta SPX, alineacion sin forward-fill y zoom sincronizado).
"""

from datetime import date, datetime
from pathlib import Path
import sys
import tempfile

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.charts import build_semaforo_chart
from src.fetch_spx import parse_stooq_csv, parse_yahoo_chart_json
from src.market_calendar import US_EASTERN, get_us_market_status
from src.metrics import build_semaforo_dataset
from src.storage import SemaforoStorage
from src.sync import sync_market_data


def run_all_tests() -> None:
    # 1. Parseo Yahoo JSON v8 + filtro de vela abierta
    ts_dec08 = int(datetime(2026, 12, 8, 9, 30, tzinfo=US_EASTERN).timestamp())
    ts_dec09 = int(datetime(2026, 12, 9, 9, 30, tzinfo=US_EASTERN).timestamp())
    ts_dec10 = int(datetime(2026, 12, 10, 9, 30, tzinfo=US_EASTERN).timestamp())
    sample_yahoo = {
        "chart": {
            "result": [
                {
                    "timestamp": [ts_dec08, ts_dec09, ts_dec10],
                    "indicators": {"quote": [{"close": [6050.25, 6080.50, 5990.10]}]},
                }
            ]
        }
    }
    df_y = parse_yahoo_chart_json(sample_yahoo, max_closed_date=date(2026, 12, 9), include_open_day=False)
    assert list(df_y["trade_date"]) == ["2026-12-08", "2026-12-09"]
    assert abs(float(df_y["spx_close"].iloc[-1]) - 6080.50) < 1e-9

    # 2. Parseo Stooq CSV (respaldo)
    sample_stooq = (
        "Date,Open,High,Low,Close,Volume\n"
        "2026-12-08,6010,6060,6000,6050.25,100\n"
        "2026-12-09,6055,6090,6040,6080.50,100\n"
        "2026-12-10,6070,6075,5980,5990.10,100\n"
    )
    df_st = parse_stooq_csv(sample_stooq, max_closed_date=date(2026, 12, 9), include_open_day=False)
    assert list(df_st["trade_date"]) == ["2026-12-08", "2026-12-09"]

    # 3. Persistencia, sincronizacion incremental y cero forward-fill en hueco de SPX
    with tempfile.TemporaryDirectory() as tmpdir:
        store = SemaforoStorage(Path(tmpdir) / "spx_test.db")
        dates = pd.bdate_range("2026-11-02", periods=8).strftime("%Y-%m-%d").tolist()

        def mock_spot(**_kw) -> pd.DataFrame:
            return pd.DataFrame(
                {
                    "trade_date": dates,
                    "open": 20.0,
                    "high": 21.0,
                    "low": 19.0,
                    "vix_spot": [20.0] * 8,
                    "source": "cboe_csv",
                }
            )

        def mock_fut(d_str: str) -> dict:
            return {
                "trade_date": d_str,
                "first_month": 12,
                "m1": 21.0,
                "m2": 22.0,
                "dte_m1": 10,
                "dte_m2": 45,
                "vix_30d_synthetic": 21.5,
                "interp_method": "linear_bracket",
                "contracts": [],
                "source": "volchart_io",
            }

        def mock_spx(**_kw) -> pd.DataFrame:
            # Omitimos dates[2] intencionadamente para verificar cero forward-fill
            return pd.DataFrame(
                {
                    "trade_date": [d for i, d in enumerate(dates) if i != 2],
                    "spx_close": [6000.0 + i * 10.0 for i in range(7)],
                    "source": "yahoo_v8",
                }
            )

        status = get_us_market_status(datetime(2026, 11, 12, 11, 0, tzinfo=US_EASTERN))
        r1 = sync_market_data(
            storage=store,
            market_status=status,
            spot_fetcher=mock_spot,
            futures_day_fetcher=mock_fut,
            spx_fetcher=mock_spx,
            max_workers=2,
        )
        assert r1.spx_upserted == 7 and r1.spx_total == 7

        r2 = sync_market_data(
            storage=store,
            market_status=status,
            spot_fetcher=mock_spot,
            futures_day_fetcher=mock_fut,
            spx_fetcher=mock_spx,
            max_workers=2,
        )
        assert r2.skipped_network is True

        df_sem, rep = build_semaforo_dataset(
            store.get_spot_df(),
            store.get_futures_df(),
            median_window=5,
            min_periods=3,
            df_spx=store.get_spx_df(),
        )
        assert rep.spx_aligned_rows == 7
        assert rep.spx_missing_dates == (dates[2],)
        assert pd.isna(df_sem.loc[df_sem["trade_date"] == dates[2], "spx_close"].iloc[0])
        assert pd.isna(df_sem.loc[df_sem["trade_date"] == dates[3], "spx_ret_1d_pct"].iloc[0])

        # 4. Verificar que ambos paneles comparten un UNICO eje X (zoom, cursor y tooltip unificados)
        fig = build_semaforo_chart(df_sem, selected_date=dates[-1], show_spx=True)
        assert all(t.xaxis == "x" for t in fig.data)
        assert any(t.yaxis == "y" for t in fig.data)
        assert any(t.yaxis == "y2" for t in fig.data)
        assert fig.layout.hovermode == "x unified"

    print("[OK] Todos los auto-tests de Fase 5B (SPX + zoom sincronizado) pasaron correctamente.")


if __name__ == "__main__":
    run_all_tests()