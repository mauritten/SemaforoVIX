"""
tests/test_fase4.py
Auto-tests deterministas de la Fase 4 (alineacion estricta, aritmetica exacta y causalidad).
"""

from pathlib import Path
import sys

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.metrics import build_semaforo_dataset, get_session_window


def run_all_tests() -> None:
    dates = pd.bdate_range("2026-01-01", periods=10).strftime("%Y-%m-%d").tolist()

    # Spot tiene 10 fechas; futuros omite dates[3] y agrega un sabado extra "2026-01-03"
    df_spot = pd.DataFrame(
        {
            "trade_date": dates,
            "vix_spot": [20.0] * 10,
            "source": ["cboe_csv"] * 10,
        }
    )
    fut_dates = [d for i, d in enumerate(dates) if i != 3] + ["2026-01-03"]
    # Rolling yields exactos en las 9 fechas alineadas: 1%, 2%, 3%, 4%, 5%, 6%, 7%, 8%, 9%
    fut_vals = [20.2, 20.4, 20.6, 20.8, 21.0, 21.2, 21.4, 21.6, 21.8, 25.0]
    df_fut = pd.DataFrame(
        {
            "trade_date": fut_dates,
            "vix_30d_synthetic": fut_vals,
            "source": ["volchart_io"] * len(fut_dates),
        }
    )

    df_out, report = build_semaforo_dataset(df_spot, df_fut, median_window=5, min_periods=3)

    # 1. Alineacion estricta (inner join sin forward-fill) y reporte de desfases
    assert report.aligned_rows == 9
    assert report.dropped_spot_only_dates == [dates[3]]
    assert report.dropped_futures_only_dates == ["2026-01-03"]
    assert dates[3] not in set(df_out["trade_date"])
    assert "2026-01-03" not in set(df_out["trade_date"])
    assert len(report.warnings) == 2

    # 2. Aritmetica exacta en fila 0: Spot=20.0, 30D=20.2 -> Spread=+0.2, RY=+1.0%, Ann=+12.1667%
    assert abs(float(df_out["spread_pts"].iloc[0]) - 0.2) < 1e-10
    assert abs(float(df_out["rolling_yield_pct"].iloc[0]) - 1.0) < 1e-10
    assert abs(float(df_out["rolling_yield_ann_pct"].iloc[0]) - (365.0 / 30.0)) < 1e-10

    # 3. Minimo de sesiones, mediana exacta y percentil extremo
    assert list(df_out["semaforo"].iloc[:3]) == ["INSUFICIENTE", "INSUFICIENTE", "VERDE"]
    assert abs(float(df_out["yield_median_1y"].iloc[2]) - 2.0) < 1e-10
    assert abs(float(df_out["yield_median_1y"].iloc[4]) - 3.0) < 1e-10
    assert abs(float(df_out["yield_pct_rank_1y"].iloc[4]) - 100.0) < 1e-10

    # 4. Prueba estrictamente causal (cero look-ahead bias):
    # Alterar bruscamente las ultimas 2 filas NO debe modificar ninguna de las primeras 7 filas
    df_fut_shocked = df_fut.copy()
    df_fut_shocked.loc[df_fut_shocked["trade_date"].isin(dates[-2:]), "vix_30d_synthetic"] = 5.0
    df_out_shocked, _ = build_semaforo_dataset(df_spot, df_fut_shocked, median_window=5, min_periods=3)

    cols_check = ["rolling_yield_pct", "yield_median_1y", "yield_pct_rank_1y", "semaforo"]
    pd.testing.assert_frame_equal(
        df_out.iloc[:7][cols_check],
        df_out_shocked.iloc[:7][cols_check],
    )
    # Y el ultimo dia (yield = -75% frente a mediana +5%) debe pasar a ROJO y percentil bajo
    assert df_out_shocked["semaforo"].iloc[-1] == "ROJO"
    assert abs(float(df_out_shocked["yield_median_1y"].iloc[-1]) - 5.0) < 1e-10

    # 5. Regla de frontera exacta: rolling_yield == mediana -> VERDE
    df_spot_eq = pd.DataFrame({"trade_date": dates[:5], "vix_spot": [20.0] * 5, "source": ["cboe_csv"] * 5})
    df_fut_eq = pd.DataFrame(
        {
            "trade_date": dates[:5],
            "vix_30d_synthetic": [21.0, 22.0, 23.0, 21.0, 22.0],  # yields: 5, 10, 15, 5, 10 -> mediana=10
            "source": ["volchart_io"] * 5,
        }
    )
    df_eq, _ = build_semaforo_dataset(df_spot_eq, df_fut_eq, median_window=5, min_periods=3)
    assert abs(float(df_eq["yield_median_1y"].iloc[4]) - 10.0) < 1e-10
    assert df_eq["semaforo"].iloc[4] == "VERDE"

    # 6. Ventana de consulta por fecha
    win, resolved = get_session_window(df_out, target_date=dates[5], n_previous=2)
    assert resolved == dates[5]
    assert len(win) == 3
    assert str(win["trade_date"].iloc[-1]) == dates[5]

    print("[OK] Todos los auto-tests de Fase 4 pasaron correctamente.")


if __name__ == "__main__":
    run_all_tests()