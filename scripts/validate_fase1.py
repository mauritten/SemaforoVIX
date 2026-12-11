"""
scripts/validate_fase1.py
Validador en consola para la Fase 1: auto-tests + estado actual del mercado + descarga real VIX Spot.
"""

from datetime import date
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.fetch_spot import fetch_vix_spot_cboe
from src.market_calendar import get_date_query_banner, get_us_market_status
from tests.test_fase1 import run_all_tests


def main() -> None:
    print("=" * 80)
    print("FASE 1 - VALIDACION: CALENDARIO AMERICANO + INGESTA VIX SPOT (CBOE)")
    print("=" * 80)

    # 1. Auto-tests obligatorios
    run_all_tests()

    # 2. Estado actual del mercado EE. UU.
    status = get_us_market_status()
    print(f"\nHora actual Nueva York (ET): {status.now_et.strftime('%Y-%m-%d %H:%M:%S %Z')}")
    print(f"Estado del mercado EE. UU. : {status.status_label}")
    print(f"Ultimo cierre oficial esp. : {status.last_expected_close_date.isoformat()}")

    if status.intraday_banner:
        print(f"\n>>> CARTEL ACTIVO: {status.intraday_banner}")
    else:
        print("\n>>> Sin cartel intradia activo en este momento.")

    # 3. Descarga real desde CBOE
    print("\nDescargando serie oficial de VIX Spot desde CBOE...")
    df_spot = fetch_vix_spot_cboe(lookback_calendar_days=500, include_open_day=False)

    print(
        f"Registros descargados: {len(df_spot)} "
        f"(desde {df_spot['trade_date'].iloc[0]} hasta {df_spot['trade_date'].iloc[-1]})"
    )
    print("\nUltimas 10 sesiones oficiales de VIX Spot:")
    print(df_spot.tail(10).to_string(index=False))

    # 4. Prueba opcional interactiva de consulta por fecha
    print("\n" + "-" * 80)
    fecha_txt = input(
        f"Prueba consultar una fecha (YYYY-MM-DD) o pulsa Enter para probar hoy ({status.today_et.isoformat()}): "
    ).strip()

    fecha_obj = status.today_et if not fecha_txt else date.fromisoformat(fecha_txt)
    banner = get_date_query_banner(fecha_obj, status)
    if banner:
        print(f"\n{banner}")

    fila = df_spot[df_spot["trade_date"] == fecha_obj.isoformat()]
    if not fila.empty:
        val = float(fila["vix_spot"].iloc[0])
        print(f"VIX Spot cierre oficial para {fecha_obj.isoformat()}: {val:.2f}")
    else:
        print(
            f"No hay cierre oficial publicado para {fecha_obj.isoformat()} "
            f"(sesion abierta, festivo EE. UU., fin de semana o fuera de rango)."
        )


if __name__ == "__main__":
    main()