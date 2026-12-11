"""
tests/test_fase2.py
Auto-tests deterministas de la Fase 2 (vencimientos CBOE + interpolacion VIX 30D sintetico).
"""

from datetime import date
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.vix_30d import (
    build_contracts_from_payload,
    get_cboe_vix_expiration,
    interpolate_vix_30d,
    interpolate_vix_30d_details,
)


def run_all_tests() -> None:
    # 1. Vencimientos oficiales CBOE verificados
    assert get_cboe_vix_expiration(2025, 12) == date(2025, 12, 17)
    assert get_cboe_vix_expiration(2026, 11) == date(2026, 11, 18)
    assert get_cboe_vix_expiration(2026, 12) == date(2026, 12, 16)
    assert get_cboe_vix_expiration(2027, 1) == date(2027, 1, 20)

    # 2. Cambio de ano en build_contracts_from_payload (diciembre mirando contrato enero)
    c_roll = build_contracts_from_payload("2025-12-17", [1, 18.8033, 20.0573])
    assert len(c_roll) == 2
    assert c_roll[0]["contract_month"] == "2026-01"
    assert c_roll[0]["expiry_date"] == "2026-01-21"
    assert c_roll[0]["days_to_expiry"] == 35
    assert c_roll[1]["contract_month"] == "2026-02"
    assert c_roll[1]["days_to_expiry"] == 63

    # 3. Interpolacion analitica exacta (incluyendo contrato a 0 DTE presente en la lista)
    c_worked = [
        {"days_to_expiry": 0, "price": 24.7417},
        {"days_to_expiry": 28, "price": 22.6881},
        {"days_to_expiry": 63, "price": 22.6527},
    ]
    det_worked = interpolate_vix_30d_details(c_worked)
    expected_worked = (33.0 / 35.0) * 22.6881 + (2.0 / 35.0) * 22.6527
    assert det_worked is not None
    assert det_worked["method"] == "linear_bracket"
    assert abs(det_worked["vix_30d_synthetic"] - expected_worked) < 1e-10

    # 4. Verificacion contra sesion real 2026-11-17 (DTE 1, 29, 64)
    c_nov17 = build_contracts_from_payload("2026-11-17", [11, 24.7417, 22.6881, 22.6527])
    assert [c["days_to_expiry"] for c in c_nov17] == [1, 29, 64]
    val_nov17 = interpolate_vix_30d(c_nov17)
    expected_nov17 = (34.0 / 35.0) * 22.6881 + (1.0 / 35.0) * 22.6527
    assert val_nov17 is not None
    assert abs(val_nov17 - expected_nov17) < 1e-10

    # 5. Contrato exacto a 30 DTE
    c_exact = [
        {"days_to_expiry": 2, "price": 17.00},
        {"days_to_expiry": 30, "price": 18.50},
        {"days_to_expiry": 58, "price": 19.50},
    ]
    det_exact = interpolate_vix_30d_details(c_exact)
    assert det_exact is not None
    assert det_exact["method"] == "exact_30d"
    assert det_exact["vix_30d_synthetic"] == 18.50

    # 6. Caso borde T1 > 30 (ej. 35 DTE tras vencimiento)
    c_post_exp = [
        {"days_to_expiry": 35, "price": 20.00},
        {"days_to_expiry": 63, "price": 21.00},
    ]
    # Por defecto (compatible con volchart_fifo.py): usa M1 directamente
    det_default = interpolate_vix_30d_details(c_post_exp)
    assert det_default is not None
    assert det_default["method"] == "front_contract_fallback"
    assert det_default["vix_30d_synthetic"] == 20.00

    # Opcional con vix_spot: interpola linealmente entre (0, 16.50) y (35, 20.00) -> 19.50 exacto
    det_spot = interpolate_vix_30d_details(c_post_exp, vix_spot=16.50)
    assert det_spot is not None
    assert det_spot["method"] == "linear_spot_to_m1"
    assert abs(det_spot["vix_30d_synthetic"] - 19.50) < 1e-10

    print("[OK] Todos los auto-tests de Fase 2 pasaron correctamente.")


if __name__ == "__main__":
    run_all_tests()