"""
src/sync.py
Orquestador de sincronizacion automatica: VIX Spot (CBOE), Futuros VIX (volchart.io) y S&P 500 (SPX).
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import threading
import time
from typing import Any, Callable

import pandas as pd
import requests

from src.fetch_futures import fetch_vix_futures_day
from src.fetch_spot import fetch_vix_spot_cboe
from src.fetch_spx import fetch_spx_daily
from src.market_calendar import MarketSessionStatus, get_us_market_status
from src.storage import DEFAULT_DB_PATH, SemaforoStorage

DEFAULT_LOOKBACK_DAYS = 400


@dataclass(frozen=True)
class SyncResult:
    skipped_network: bool
    spot_upserted: int
    futures_requested: int
    futures_upserted: int
    futures_unavailable: list[str]
    futures_errors: list[str]
    market_status: MarketSessionStatus
    spot_max_date: str | None
    futures_max_date: str | None
    spot_total: int
    futures_total: int
    spx_upserted: int = 0
    spx_max_date: str | None = None
    spx_total: int = 0
    spx_error: str | None = None


def _default_futures_fetcher_factory() -> Callable[[str], dict[str, Any] | None]:
    thread_local = threading.local()

    def _fetch(trade_date_str: str) -> dict[str, Any] | None:
        session = getattr(thread_local, "session", None)
        if session is None:
            session = requests.Session()
            thread_local.session = session
        rec = fetch_vix_futures_day(trade_date_str, session=session)
        time.sleep(0.05)
        return rec

    return _fetch


def sync_market_data(
    storage: SemaforoStorage | None = None,
    lookback_calendar_days: int = DEFAULT_LOOKBACK_DAYS,
    force_refresh: bool = False,
    max_workers: int = 4,
    batch_size: int = 25,
    progress_callback: Callable[[int, int, str], None] | None = None,
    market_status: MarketSessionStatus | None = None,
    spot_fetcher: Callable[..., pd.DataFrame] = fetch_vix_spot_cboe,
    futures_day_fetcher: Callable[[str], dict[str, Any] | None] | None = None,
    spx_fetcher: Callable[..., pd.DataFrame] | None = None,
) -> SyncResult:
    store = storage if storage is not None else SemaforoStorage(DEFAULT_DB_PATH)
    status = market_status if market_status is not None else get_us_market_status()
    expected_iso = status.last_expected_close_date.isoformat()
    min_window_iso = (status.today_et - timedelta(days=lookback_calendar_days)).isoformat()

    # En ejecucion real sincroniza SPX automaticamente; en tests con mocks de Spot solo si se pasa spx_fetcher
    effective_spx_fetcher = (
        spx_fetcher
        if spx_fetcher is not None
        else (fetch_spx_daily if spot_fetcher is fetch_vix_spot_cboe else None)
    )

    summary_before = store.get_summary()
    spot_dates_window = store.get_spot_dates(min_date=min_window_iso)
    fut_dates_set = set(store.get_futures_dates())
    missing_before = [d for d in spot_dates_window if d not in fut_dates_set]

    spx_is_fresh = (
        effective_spx_fetcher is None
        or (
            summary_before["spx_max_date"] is not None
            and summary_before["spx_max_date"] >= expected_iso
            and summary_before["spx_count"] > 0
        )
    )

    already_fresh = (
        not force_refresh
        and summary_before["spot_max_date"] is not None
        and summary_before["spot_max_date"] >= expected_iso
        and len(spot_dates_window) > 0
        and len(missing_before) == 0
        and spx_is_fresh
    )

    if already_fresh:
        return SyncResult(
            skipped_network=True,
            spot_upserted=0,
            futures_requested=0,
            futures_upserted=0,
            futures_unavailable=[],
            futures_errors=[],
            market_status=status,
            spot_max_date=summary_before["spot_max_date"],
            futures_max_date=summary_before["futures_max_date"],
            spot_total=summary_before["spot_count"],
            futures_total=summary_before["futures_count"],
            spx_upserted=0,
            spx_max_date=summary_before["spx_max_date"],
            spx_total=summary_before["spx_count"],
            spx_error=None,
        )

    # 1. VIX Spot (CBOE)
    spot_upserted = 0
    if force_refresh or summary_before["spot_max_date"] is None or summary_before["spot_max_date"] < expected_iso:
        df_spot = spot_fetcher(
            lookback_calendar_days=lookback_calendar_days,
            include_open_day=False,
        )
        spot_upserted = store.upsert_spot_df(df_spot)

    # 2. S&P 500 (SPX) - 1 peticion rapida con tolerancia a fallos
    spx_upserted = 0
    spx_error: str | None = None
    if effective_spx_fetcher is not None and (force_refresh or not spx_is_fresh):
        try:
            df_spx = effective_spx_fetcher(
                lookback_calendar_days=lookback_calendar_days,
                include_open_day=False,
            )
            spx_upserted = store.upsert_spx_df(df_spx)
        except Exception as exc:
            spx_error = str(exc)

    # 3. Futuros VIX (solo hueco faltante)
    target_spot_dates = store.get_spot_dates(min_date=min_window_iso)
    fut_dates_set = set(store.get_futures_dates())
    pending_dates = [d for d in target_spot_dates if d not in fut_dates_set]

    futures_upserted = 0
    futures_unavailable: list[str] = []
    futures_errors: list[str] = []

    if pending_dates:
        fetcher = (
            futures_day_fetcher
            if futures_day_fetcher is not None
            else _default_futures_fetcher_factory()
        )
        buffer: list[dict[str, Any]] = []
        done = 0
        total = len(pending_dates)
        workers = max(1, min(max_workers, total))

        with ThreadPoolExecutor(max_workers=workers) as pool:
            future_map = {pool.submit(fetcher, d_str): d_str for d_str in pending_dates}
            for fut in as_completed(future_map):
                d_str = future_map[fut]
                done += 1
                try:
                    rec = fut.result()
                    if rec is None:
                        futures_unavailable.append(d_str)
                    else:
                        buffer.append(rec)
                except Exception as exc:
                    futures_errors.append(f"{d_str}: {exc}")

                if len(buffer) >= batch_size:
                    futures_upserted += store.upsert_futures_records(buffer)
                    buffer.clear()

                if progress_callback is not None:
                    progress_callback(done, total, d_str)

        if buffer:
            futures_upserted += store.upsert_futures_records(buffer)
            buffer.clear()

    now_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
    store.set_meta("last_sync_utc", now_utc)
    summary_after = store.get_summary()

    return SyncResult(
        skipped_network=False,
        spot_upserted=spot_upserted,
        futures_requested=len(pending_dates),
        futures_upserted=futures_upserted,
        futures_unavailable=sorted(futures_unavailable),
        futures_errors=sorted(futures_errors),
        market_status=status,
        spot_max_date=summary_after["spot_max_date"],
        futures_max_date=summary_after["futures_max_date"],
        spot_total=summary_after["spot_count"],
        futures_total=summary_after["futures_count"],
        spx_upserted=spx_upserted,
        spx_max_date=summary_after["spx_max_date"],
        spx_total=summary_after["spx_count"],
        spx_error=spx_error,
    )