"""
scripts/validate_fase2.py
Validador en consola para la Fase 2: auto-tests + descarga real de futuros VIX y calculo 30D sintetico.
"""

from datetime import date
from pathlib import Path
import sys

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.fetch_futures import fetch_vix_futures_day, fetch_vix_futures_recent
from src.market_calendar import get_date_query_banner, get_us_market_status
from tests.test_fase2 import run_all_tests


def main() -> None:
    print("=" * 88)
    print("FASE 2 - VALIDACION: FUTUROS VIX (VOLCHART.IO) + CALCULO VIX 30D SINTETICO")
    print("=" * 88)

    # 1. Auto-tests matematicos obligatorios
    run_all_tests()

    # 2. Estado horario mercado EE. UU.
    status = get_us_market_status()
    print(f"\nHora actual Nueva York (ET): {status.now_et.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    print(f"Estado del mercado EE. UU. : {status.status_label}")
    print(f"Ultimo cierre oficial esp. : {status.last_expected_close_date.isoformat()}")
    if status.intraday_banner:
        print(f"\n>>> CARTEL ACTIVO: {status.intraday_banner}")

    # 3. Descarga real de las ultimas 5 sesiones cerradas
    print("\nDescargando ultimas 5 sesiones oficiales de futuros VIX desde volchart.io...")
    df_recent = fetch_vix_futures_recent(n_sessions=5, include_open_day=False)

    if df_recent.empty:
        print("[ERROR] No se pudieron descargar sesiones recientes desde volchart.io.")
        return

    resumen = df_recent[
        ["trade_date", "m1", "dte_m1", "m2", "dte_m2", "vix_30d_synthetic", "interp_method"]
    ].copy()
    resumen.columns = ["Fecha", "M1", "DTE1", "M2", "DTE2", "VIX 30D Sint.", "Metodo"]
    for col in ["M1", "M2", "VIX 30D Sint."]:
        resumen[col] = resumen[col].round(4)

    print("\nUltimas 5 sesiones descargadas:")
    print(resumen.to_string(index=False))

    # 4. Auditoria detallada opcional de una fecha concreta
    print("\n" + "-" * 88)
    default_date = str(df_recent["trade_date"].iloc[-1])
    fecha_txt = input(
        f"Introduce una fecha (YYYY-MM-DD) para auditar la curva completa [Enter = {default_date}]: "
    ).strip()
    fecha_objetivo = default_date if not fecha_txt else fecha_txt

    banner = get_date_query_banner(date.fromisoformat(fecha_objetivo), status)
    if banner:
        print(f"\n{banner}")

    rec = fetch_vix_futures_day(fecha_objetivo)
    if rec is None:
        print(f"No se encontraron futuros VIX publicados para {fecha_objetivo}.")
        return

    df_curve = pd.DataFrame(rec["contracts"])
    print(f"\nCurva completa de futuros VIX para {fecha_objetivo}:")
    print(df_curve.to_string(index=False))

    det = rec["interp_details"]
    print("\nDetalle del calculo VIX 30D Sintetico:")
    print(f"  Metodo : {det['method']}")
    if det["t2"] is not None:
        print(
            f"  Tramo  : T1={det['t1']:.0f}d (P1={det['p1']:.4f}, peso={det['w1']*100:.2f}%) | "
            f"T2={det['t2']:.0f}d (P2={det['p2']:.4f}, peso={det['w2']*100:.2f}%)"
        )
    else:
        print(f"  Punto  : T1={det['t1']:.0f}d (P1={det['p1']:.4f}, peso=100.00%)")
    print(f"  VIX 30D: {det['vix_30d_synthetic']:.4f}")


if __name__ == "__main__":
    main()