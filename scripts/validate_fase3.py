"""
scripts/validate_fase3.py
Validador en consola para la Fase 3: auto-tests + arranque en frio real + comprobacion de cache.
"""

from pathlib import Path
import sys
import time

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.storage import DEFAULT_DB_PATH, SemaforoStorage
from src.sync import sync_market_data
from tests.test_fase3 import run_all_tests


def _print_progress(done: int, total: int, current_date: str) -> None:
    if done == 1 or done == total or done % 25 == 0:
        pct = (done / total) * 100.0
        print(f"  Progreso futuros: {done}/{total} ({pct:5.1f}%) - ultima procesada: {current_date}")


def main() -> None:
    print("=" * 88)
    print("FASE 3 - VALIDACION: SQLITE UNIFICADA + SINCRONIZACION INTELIGENTE")
    print("=" * 88)

    # 1. Auto-tests deterministas
    run_all_tests()

    store = SemaforoStorage(DEFAULT_DB_PATH)
    print(f"\nBase de datos unificada: {DEFAULT_DB_PATH}")

    # 2. Primera sincronizacion (arranque en frio o actualizacion incremental)
    print("\n[Ejecucion 1] Sincronizando datos reales (CBOE Spot + volchart.io Futuros)...")
    t0 = time.perf_counter()
    res1 = sync_market_data(storage=store, progress_callback=_print_progress)
    dt1 = time.perf_counter() - t0

    if res1.market_status.intraday_banner:
        print(f"\n>>> CARTEL ACTIVO: {res1.market_status.intraday_banner}")

    print(
        f"\nResultado Ejecucion 1 ({dt1:.2f}s):"
        f"\n  - Red omitida (cache al dia): {res1.skipped_network}"
        f"\n  - Spot guardados/actualiz.  : {res1.spot_upserted} (total DB: {res1.spot_total}, max: {res1.spot_max_date})"
        f"\n  - Futuros pedidos/guardados : {res1.futures_requested} / {res1.futures_upserted} "
        f"(total DB: {res1.futures_total}, max: {res1.futures_max_date})"
        f"\n  - Futuros no disponibles    : {len(res1.futures_unavailable)} {res1.futures_unavailable[:5]}"
        f"\n  - Errores de red            : {len(res1.futures_errors)}"
    )

    # 3. Segunda ejecucion inmediata para validar que no repite descargas
    print("\n[Ejecucion 2] Verificando que la segunda ejecucion usa cache sin redescargar...")
    t1 = time.perf_counter()
    res2 = sync_market_data(storage=store)
    dt2 = time.perf_counter() - t1

    print(
        f"Resultado Ejecucion 2 ({dt2:.3f}s):"
        f"\n  - Red omitida (cache al dia): {res2.skipped_network}"
        f"\n  - Futuros pedidos           : {res2.futures_requested}"
    )

    # 4. Muestra de auditoria desde SQLite
    df_spot = store.get_spot_df()
    df_fut = store.get_futures_df()
    print("\nUltimas 5 filas de VIX Spot en SQLite:")
    print(df_spot.tail(5)[["trade_date", "vix_spot", "source"]].to_string(index=False))

    print("\nUltimas 5 filas de Futuros VIX en SQLite:")
    print(
        df_fut.tail(5)[["trade_date", "m1", "m2", "vix_30d_synthetic", "interp_method"]].to_string(index=False)
    )


if __name__ == "__main__":
    main()