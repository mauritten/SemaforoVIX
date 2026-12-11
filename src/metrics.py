"""
src/metrics.py
Motor cuantitativo puro del Semaforo VIX (con alineacion opcional de S&P 500 sin forward-fill).
"""

from dataclasses import dataclass
import numpy as np
import pandas as pd

MEDIAN_WINDOW_SESSIONS = 252
MEDIAN_MIN_PERIODS = 30
CALENDAR_DAYS_YEAR = 365.0
SYNTHETIC_HORIZON_DAYS = 30.0


@dataclass(frozen=True)
class AlignmentReport:
    spot_rows: int
    futures_rows: int
    aligned_rows: int
    dropped_spot_only_dates: list[str]
    dropped_futures_only_dates: list[str]
    spot_sources: list[str]
    futures_sources: list[str]
    warnings: list[str]
    spx_aligned_rows: int = 0
    spx_missing_dates: tuple[str, ...] = ()


def _causal_percentile_rank(window_values: np.ndarray) -> float:
    """Percentil estrictamente causal del ultimo valor respecto a la ventana [t-w+1 .. t]."""
    current = window_values[-1]
    return float((np.sum(window_values <= current) / len(window_values)) * 100.0)


def build_semaforo_dataset(
    df_spot: pd.DataFrame,
    df_futures: pd.DataFrame,
    median_window: int = MEDIAN_WINDOW_SESSIONS,
    min_periods: int = MEDIAN_MIN_PERIODS,
    df_spx: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, AlignmentReport]:
    if df_spot.empty or df_futures.empty:
        report = AlignmentReport(
            spot_rows=len(df_spot),
            futures_rows=len(df_futures),
            aligned_rows=0,
            dropped_spot_only_dates=[],
            dropped_futures_only_dates=[],
            spot_sources=[],
            futures_sources=[],
            warnings=["Una o ambas series de entrada estan vacias."],
        )
        return pd.DataFrame(), report

    spot = df_spot.copy()
    fut = df_futures.copy()

    spot["trade_date"] = spot["trade_date"].astype(str).str.strip()
    fut["trade_date"] = fut["trade_date"].astype(str).str.strip()

    spot = spot.sort_values("trade_date").drop_duplicates(subset=["trade_date"], keep="last")
    fut = fut.sort_values("trade_date").drop_duplicates(subset=["trade_date"], keep="last")

    spot_dates = set(spot["trade_date"])
    fut_dates = set(fut["trade_date"])
    dropped_spot_only = sorted(spot_dates - fut_dates)
    dropped_fut_only = sorted(fut_dates - spot_dates)

    spot_sources = (
        sorted(spot["source"].dropna().astype(str).unique().tolist())
        if "source" in spot.columns
        else []
    )
    fut_sources = (
        sorted(fut["source"].dropna().astype(str).unique().tolist())
        if "source" in fut.columns
        else []
    )

    spot_cols = [c for c in ["trade_date", "vix_spot", "source"] if c in spot.columns]
    fut_cols = [
        c
        for c in [
            "trade_date",
            "m1",
            "m2",
            "dte_m1",
            "dte_m2",
            "vix_30d_synthetic",
            "interp_method",
            "source",
        ]
        if c in fut.columns
    ]

    merged = (
        pd.merge(
            spot[spot_cols],
            fut[fut_cols],
            on="trade_date",
            how="inner",
            suffixes=("_spot", "_futures"),
        )
        .sort_values("trade_date")
        .reset_index(drop=True)
    )

    merged["vix_spot"] = pd.to_numeric(merged["vix_spot"], errors="coerce")
    merged["vix_30d_synthetic"] = pd.to_numeric(merged["vix_30d_synthetic"], errors="coerce")
    merged = merged.dropna(subset=["vix_spot", "vix_30d_synthetic"])
    merged = merged[(merged["vix_spot"] > 0.0) & (merged["vix_30d_synthetic"] > 0.0)].reset_index(drop=True)

    merged["spread_pts"] = merged["vix_30d_synthetic"] - merged["vix_spot"]
    merged["rolling_yield_pct"] = ((merged["vix_30d_synthetic"] / merged["vix_spot"]) - 1.0) * 100.0
    merged["rolling_yield_ann_pct"] = (
        merged["rolling_yield_pct"] * (CALENDAR_DAYS_YEAR / SYNTHETIC_HORIZON_DAYS)
    )

    merged["yield_median_1y"] = (
        merged["rolling_yield_pct"]
        .rolling(window=median_window, min_periods=min_periods, center=False)
        .median()
    )
    merged["yield_vs_median_pct"] = merged["rolling_yield_pct"] - merged["yield_median_1y"]
    merged["yield_pct_rank_1y"] = (
        merged["rolling_yield_pct"]
        .rolling(window=median_window, min_periods=min_periods, center=False)
        .apply(_causal_percentile_rank, raw=True)
    )

    merged["semaforo"] = np.where(
        merged["yield_median_1y"].isna(),
        "INSUFICIENTE",
        np.where(merged["rolling_yield_pct"] >= merged["yield_median_1y"], "VERDE", "ROJO"),
    )

    # Cruce opcional de SPX por fecha exacta (sin forward-fill)
    spx_aligned_rows = 0
    spx_missing: list[str] = []
    if df_spx is not None and not df_spx.empty and "spx_close" in df_spx.columns:
        spx = df_spx[["trade_date", "spx_close"]].copy()
        spx["trade_date"] = spx["trade_date"].astype(str).str.strip()
        spx["spx_close"] = pd.to_numeric(spx["spx_close"], errors="coerce")
        spx = (
            spx.dropna(subset=["spx_close"])
            .sort_values("trade_date")
            .drop_duplicates(subset=["trade_date"], keep="last")
        )
        merged = pd.merge(merged, spx, on="trade_date", how="left")
        merged["spx_ret_1d_pct"] = merged["spx_close"].pct_change(fill_method=None) * 100.0
        spx_aligned_rows = int(merged["spx_close"].notna().sum())
        spx_missing = merged.loc[merged["spx_close"].isna(), "trade_date"].tolist()
    else:
        merged["spx_close"] = np.nan
        merged["spx_ret_1d_pct"] = np.nan

    warnings: list[str] = []
    if dropped_spot_only:
        warnings.append(
            f"Se excluyeron {len(dropped_spot_only)} fechas presentes solo en VIX Spot (sin par en futuros)."
        )
    if dropped_fut_only:
        warnings.append(
            f"Se excluyeron {len(dropped_fut_only)} fechas presentes solo en Futuros (sin par en VIX Spot)."
        )
    if len(spot_sources) > 1:
        warnings.append(f"Mezcla de fuentes detectada en VIX Spot: {spot_sources}")
    if len(fut_sources) > 1:
        warnings.append(f"Mezcla de fuentes detectada en Futuros: {fut_sources}")
    if df_spx is not None and not df_spx.empty and spx_missing:
        warnings.append(
            f"SPX sin cierre coincidente en {len(spx_missing)} sesiones (se mantienen vacias sin forward-fill)."
        )

    report = AlignmentReport(
        spot_rows=len(spot),
        futures_rows=len(fut),
        aligned_rows=len(merged),
        dropped_spot_only_dates=dropped_spot_only,
        dropped_futures_only_dates=dropped_fut_only,
        spot_sources=spot_sources,
        futures_sources=fut_sources,
        warnings=warnings,
        spx_aligned_rows=spx_aligned_rows,
        spx_missing_dates=tuple(spx_missing),
    )
    return merged, report


def get_session_window(
    df_semaforo: pd.DataFrame,
    target_date: str | None = None,
    n_previous: int = 10,
) -> tuple[pd.DataFrame, str | None]:
    if df_semaforo.empty:
        return pd.DataFrame(), None

    if target_date is None:
        idx = len(df_semaforo) - 1
        resolved_date = str(df_semaforo["trade_date"].iloc[idx])
    else:
        matches = df_semaforo.index[df_semaforo["trade_date"] == target_date]
        if matches.empty:
            return pd.DataFrame(), None
        idx = int(matches[0])
        resolved_date = target_date

    start = max(0, idx - n_previous)
    return df_semaforo.iloc[start : idx + 1].copy(), resolved_date