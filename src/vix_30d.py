"""
src/vix_30d.py
Calculo puro de vencimientos CBOE de futuros VIX y futuro sintetico constante a 30 dias (F_30D).
"""

from datetime import date, datetime, timedelta
from typing import Any


def get_cboe_vix_expiration(year: int, month: int) -> date:
    """
    Calcula la fecha oficial de vencimiento CBOE del futuro mensual del VIX:
    el miercoles situado exactamente 30 dias calendario antes del tercer viernes del mes siguiente.
    """
    next_month = month + 1 if month < 12 else 1
    next_year = year if month < 12 else year + 1

    first_day = date(next_year, next_month, 1)
    days_to_first_friday = (4 - first_day.weekday()) % 7
    first_friday = first_day + timedelta(days=days_to_first_friday)
    third_friday = first_friday + timedelta(days=14)

    return third_friday - timedelta(days=30)


def build_contracts_from_payload(
    trade_date_str: str,
    payload: list[Any],
) -> list[dict[str, Any]]:
    """
    Transforma el payload [mes_inicial, p1, p2, ..., p9] de volchart.io en una lista
    ordenada de contratos con fecha de vencimiento oficial CBOE y dias a vencimiento (DTE).
    """
    if not isinstance(payload, list) or len(payload) < 3:
        return []

    try:
        first_month = int(payload[0])
        prices = [float(x) for x in payload[1:] if x is not None and float(x) > 0]
    except (ValueError, TypeError):
        return []

    if not (1 <= first_month <= 12) or not prices:
        return []

    trade_dt = datetime.strptime(trade_date_str, "%Y-%m-%d").date()
    cur_year = trade_dt.year
    if first_month < trade_dt.month:
        cur_year += 1

    contracts: list[dict[str, Any]] = []
    m = first_month
    y = cur_year

    for idx, price in enumerate(prices, start=1):
        exp_dt = get_cboe_vix_expiration(y, m)
        dte = (exp_dt - trade_dt).days
        contracts.append(
            {
                "order": idx,
                "contract_month": f"{y}-{m:02d}",
                "expiry_date": exp_dt.strftime("%Y-%m-%d"),
                "days_to_expiry": dte,
                "price": price,
            }
        )
        m += 1
        if m > 12:
            m = 1
            y += 1

    return contracts


def interpolate_vix_30d_details(
    contracts: list[dict[str, Any]],
    target_days: float = 30.0,
    vix_spot: float | None = None,
) -> dict[str, Any] | None:
    """
    Calcula el VIX sintetico a 'target_days' (30D por defecto) y devuelve los detalles
    auditables de la interpolacion (pesos, contratos usados y metodo aplicado).
    """
    valid = sorted(
        [c for c in contracts if c["days_to_expiry"] >= 0],
        key=lambda c: c["days_to_expiry"],
    )
    if not valid:
        return None

    # Caso 1: existe un contrato exactamente a 30 dias
    for c in valid:
        if float(c["days_to_expiry"]) == target_days:
            return {
                "vix_30d_synthetic": float(c["price"]),
                "method": "exact_30d",
                "t1": float(c["days_to_expiry"]),
                "p1": float(c["price"]),
                "w1": 1.0,
                "t2": None,
                "p2": None,
                "w2": 0.0,
            }

    # Caso 2: interpolacion lineal entre los dos contratos que rodean 30 dias (T1 <= 30 <= T2)
    for i in range(len(valid) - 1):
        c1, c2 = valid[i], valid[i + 1]
        t1, p1 = float(c1["days_to_expiry"]), float(c1["price"])
        t2, p2 = float(c2["days_to_expiry"]), float(c2["price"])
        if t1 <= target_days <= t2 and t2 != t1:
            w2 = (target_days - t1) / (t2 - t1)
            w1 = 1.0 - w2
            val = w1 * p1 + w2 * p2
            return {
                "vix_30d_synthetic": float(val),
                "method": "linear_bracket",
                "t1": t1,
                "p1": p1,
                "w1": w1,
                "t2": t2,
                "p2": p2,
                "w2": w2,
            }

    # Caso borde: el primer vencimiento ya tiene DTE > 30 (tras vencimiento de ciclo de 5 semanas)
    first = valid[0]
    t1, p1 = float(first["days_to_expiry"]), float(first["price"])
    if t1 > target_days and vix_spot is not None:
        w2 = target_days / t1
        w1 = 1.0 - w2
        val = w1 * float(vix_spot) + w2 * p1
        return {
            "vix_30d_synthetic": float(val),
            "method": "linear_spot_to_m1",
            "t1": 0.0,
            "p1": float(vix_spot),
            "w1": w1,
            "t2": t1,
            "p2": p1,
            "w2": w2,
        }

    return {
        "vix_30d_synthetic": float(p1),
        "method": "front_contract_fallback",
        "t1": t1,
        "p1": p1,
        "w1": 1.0,
        "t2": None,
        "p2": None,
        "w2": 0.0,
    }


def interpolate_vix_30d(
    contracts: list[dict[str, Any]],
    target_days: float = 30.0,
    vix_spot: float | None = None,
) -> float | None:
    """Atajo que devuelve unicamente el valor numerico de VIX 30D sintetico."""
    details = interpolate_vix_30d_details(
        contracts=contracts,
        target_days=target_days,
        vix_spot=vix_spot,
    )
    return None if details is None else float(details["vix_30d_synthetic"])