"""
scripts/validate_fase4.py
Validador en consola para la Fase 4: auto-tests + auditoria real del Semaforo VIX desde SQLite.
"""

from datetime import date
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.market_calendar import get_date_query_banner, get_us_market_status
from src.metrics import build_semaforo_dataset, get_session_window
from src.storage import DEFAULT_DB_PATH, SemaforoStorage
from tests.test_fase4 import run_all_tests


def _format_table(df_window):
    cols = [
        "trade_date",
        "vix_spot",
        "vix_30d_synthetic",
        "spread_pts",
        "rolling_yield_pct",
        "rolling_yield_ann_pct",
        "yield_median_1y",
        "yield_pct_rank_1y",
        "semaforo",
    ]
    out = df_window[cols].copy()
    out.columns = [
        "Fecha",
        "VIX Spot",
        "VIX 30D",
        "Spread(pts)",
        "RY(%)",
        "RY Anual(%)",
        "Mediana 1Y",
        "Pct 1Y",
        "Semaforo",
    ]
    for col in ["VIX Spot", "VIX 30D", "Spread(pts)", "RY(%)", "RY Anual(%)", "Mediana 1Y"]:
        out[col] = out[col].round(2)
    out["Pct 1Y"] = out["Pct 1Y"].round(1)
    return out


def main() -> None:
    print("=" * 104)
    print("FASE 4 - VALIDACION: ALINEACION ESTRICTA + MOTOR CUANTITATIVO DEL SEMAFORO VIX")
    print("=" * 104)

    # 1. Auto-tests obligatorios
    run_all_tests()

    # 2. Cargar datos persistidos en Fase 3
    store = SemaforoStorage(DEFAULT_DB_PATH)
    df_spot = store.get_spot_df()
    df_fut = store.get_futures_df()

    if df_spot.empty or df_fut.empty:
        print("[ERROR] La base SQLite esta vacia. Ejecuta primero scripts/validate_fase3.py.")
        return

    df_sem, report = build_semaforo_dataset(df_spot, df_fut)

    print(
        f"\nInforme de alineacion:"
        f"\n  - Filas VIX Spot : {report.spot_rows} (fuentes: {report.spot_sources})"
        f"\n  - Filas Futuros  : {report.futures_rows} (fuentes: {report.futures_sources})"
        f"\n  - Filas alineadas: {report.aligned_rows} "
        f"({df_sem['trade_date'].iloc[0]} -> {df_sem['trade_date'].iloc[-1]})"
    )
    if report.warnings:
        for w in report.warnings:
            print(f"  [AVISO] {w}")
    else:
        print("  - Desfases/mezclas: Ninguno (alineacion 100% exacta).")

    # 3. Estado horario mercado EE. UU.
    status = get_us_market_status()
    if status.intraday_banner:
        print(f"\n>>> CARTEL ACTIVO: {status.intraday_banner}")

    # 4. Resumen del ultimo cierre oficial
    last = df_sem.iloc[-1]
    print("\n" + "-" * 104)
    print(f"ULTIMO CIERRE OFICIAL DISPONIBLE: {last['trade_date']}  |  SEMAFORO: [{last['semaforo']}]")
    print("-" * 104)
    print(
        f"  VIX Spot           : {last['vix_spot']:.2f}\n"
        f"  VIX 30D Sintetico  : {last['vix_30d_synthetic']:.2f}\n"
        f"  Spread (30D - Spot): {last['spread_pts']:+.2f} pts\n"
        f"  Rolling Yield (30D): {last['rolling_yield_pct']:+.2f}%  (Anualizado 365/30: {last['rolling_yield_ann_pct']:+.2f}%)\n"
        f"  Mediana Movil 1Y   : {last['yield_median_1y']:+.2f}%  (Diferencia vs mediana: {last['yield_vs_median_pct']:+.2f}%)\n"
        f"  Percentil 1Y       : {last['yield_pct_rank_1y']:.1f}%"
    )

    print("\nUltimas 11 sesiones alineadas:")
    win_last, _ = get_session_window(df_sem, target_date=None, n_previous=10)
    print(_format_table(win_last).to_string(index=False))

    # 5. Prueba interactiva de consulta por fecha
    print("\n" + "-" * 104)
    fecha_txt = input(
        f"Consulta una fecha (YYYY-MM-DD) o pulsa Enter para probar hoy ({status.today_et.isoformat()}): "
    ).strip()
    fecha_obj = status.today_et if not fecha_txt else date.fromisoformat(fecha_txt)

    banner = get_date_query_banner(fecha_obj, status)
    if banner:
        print(f"\n{banner}")

    win_q, resolved = get_session_window(df_sem, target_date=fecha_obj.isoformat(), n_previous=10)
    if resolved is None:
        print(
            f"No hay cierre oficial alineado para {fecha_obj.isoformat()} "
            f"(sesion abierta, festivo, fin de semana o fuera del historico)."
        )
    else:
        print(f"\nVentana de 11 sesiones hasta {resolved}:")
        print(_format_table(win_q).to_string(index=False))


if __name__ == "__main__":
    main()