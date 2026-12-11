"""
tests/test_fase3.py
Auto-tests deterministas de la Fase 3 (SQLite unificada + sincronizacion incremental).
"""

from datetime import datetime
from pathlib import Path
import sys
import tempfile
import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.market_calendar import US_EASTERN, get_us_market_status
from src.storage import SemaforoStorage
from src.sync import sync_market_data


def run_all_tests() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_semaforo.db"
        store = SemaforoStorage(db_path)

        spot_calls = 0
        fut_calls: list[str] = []

        def mock_spot_day1(lookback_calendar_days: int = 400, include_open_day: bool = False) -> pd.DataFrame:
            nonlocal spot_calls
            spot_calls += 1
            return pd.DataFrame(
                [
                    {"trade_date": "2026-12-07", "open": 22.24, "high": 24.71, "low": 21.33, "vix_spot": 23.26, "source": "cboe_csv"},
                    {"trade_date": "2026-12-08", "open": 22.39, "high": 23.66, "low": 21.40, "vix_spot": 21.83, "source": "cboe_csv"},
                ]
            )

        def mock_fut_day(d_str: str) -> dict:
            fut_calls.append(d_str)
            return {
                "trade_date": d_str,
                "first_month": 12,
                "m1": 21.5,
                "m2": 22.0,
                "dte_m1": 8,
                "dte_m2": 43,
                "vix_30d_synthetic": 21.8143,
                "interp_method": "linear_bracket",
                "contracts": [{"order": 1, "days_to_expiry": 8, "price": 21.5}],
                "source": "volchart_io",
            }

        # 1. Arranque en frio (miercoles 2026-12-09 11:00 ET -> ultimo cierre oficial 2026-12-08)
        status_day1 = get_us_market_status(datetime(2026, 12, 9, 11, 0, tzinfo=US_EASTERN))
        r1 = sync_market_data(
            storage=store,
            market_status=status_day1,
            spot_fetcher=mock_spot_day1,
            futures_day_fetcher=mock_fut_day,
            max_workers=2,
        )
        assert r1.skipped_network is False
        assert r1.spot_upserted == 2
        assert r1.futures_requested == 2
        assert r1.futures_upserted == 2
        assert r1.spot_total == 2 and r1.futures_total == 2

        # 2. Segunda ejecucion inmediata -> debe saltar la red (0 llamadas adicionales)
        r2 = sync_market_data(
            storage=store,
            market_status=status_day1,
            spot_fetcher=mock_spot_day1,
            futures_day_fetcher=mock_fut_day,
            max_workers=2,
        )
        assert r2.skipped_network is True
        assert r2.futures_requested == 0
        assert spot_calls == 1
        assert len(fut_calls) == 2

        # 3. Dia siguiente tras cierre (2026-12-09 17:00 ET) -> descarga SOLO la sesion nueva
        def mock_spot_day2(lookback_calendar_days: int = 400, include_open_day: bool = False) -> pd.DataFrame:
            nonlocal spot_calls
            spot_calls += 1
            return pd.DataFrame(
                [
                    {"trade_date": "2026-12-07", "open": 22.24, "high": 24.71, "low": 21.33, "vix_spot": 23.26, "source": "cboe_csv"},
                    {"trade_date": "2026-12-08", "open": 22.39, "high": 23.66, "low": 21.40, "vix_spot": 21.83, "source": "cboe_csv"},
                    {"trade_date": "2026-12-09", "open": 21.80, "high": 22.10, "low": 20.50, "vix_spot": 20.90, "source": "cboe_csv"},
                ]
            )

        status_day2 = get_us_market_status(datetime(2026, 12, 9, 17, 0, tzinfo=US_EASTERN))
        r3 = sync_market_data(
            storage=store,
            market_status=status_day2,
            spot_fetcher=mock_spot_day2,
            futures_day_fetcher=mock_fut_day,
            max_workers=2,
        )
        assert r3.skipped_network is False
        assert r3.futures_requested == 1
        assert r3.futures_upserted == 1
        assert fut_calls[-1] == "2026-12-09"
        assert r3.spot_total == 3 and r3.futures_total == 3

        # 4. Idempotencia de force_refresh=True (no duplica registros)
        r4 = sync_market_data(
            storage=store,
            market_status=status_day2,
            spot_fetcher=mock_spot_day2,
            futures_day_fetcher=mock_fut_day,
            force_refresh=True,
            max_workers=2,
        )
        assert r4.skipped_network is False
        assert r4.futures_requested == 0
        assert r4.spot_total == 3 and r4.futures_total == 3

    print("[OK] Todos los auto-tests de Fase 3 pasaron correctamente.")


if __name__ == "__main__":
    run_all_tests()