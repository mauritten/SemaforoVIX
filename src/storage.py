"""
src/storage.py
Persistencia unificada en SQLite para VIX Spot, futuros VIX (30D sintetico), SPX y metadatos.
"""

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterator

import pandas as pd

DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "semaforo_vix.db"


class SemaforoStorage:
    """Gestiona la cache local persistente en SQLite con operaciones UPSERT idempotentes."""

    def __init__(self, db_path: Path = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Abre conexion SQLite, hace commit/rollback automatico y cierra siempre el handle (clave en Windows)."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS vix_spot_daily (
                    trade_date TEXT PRIMARY KEY,
                    open REAL,
                    high REAL,
                    low REAL,
                    vix_spot REAL NOT NULL,
                    source TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS vix_futures_sessions (
                    trade_date TEXT PRIMARY KEY,
                    first_month INTEGER NOT NULL,
                    m1 REAL, m2 REAL, m3 REAL, m4 REAL, m5 REAL,
                    m6 REAL, m7 REAL, m8 REAL, m9 REAL,
                    dte_m1 INTEGER,
                    dte_m2 INTEGER,
                    vix_30d_synthetic REAL NOT NULL,
                    interp_method TEXT NOT NULL,
                    contracts_json TEXT NOT NULL,
                    source TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS spx_daily (
                    trade_date TEXT PRIMARY KEY,
                    spx_close REAL NOT NULL,
                    source TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sync_metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )

    def upsert_spot_df(self, df_spot: pd.DataFrame) -> int:
        if df_spot.empty:
            return 0

        now_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
        rows = [
            (
                str(row.trade_date),
                None if pd.isna(row.open) else float(row.open),
                None if pd.isna(row.high) else float(row.high),
                None if pd.isna(row.low) else float(row.low),
                float(row.vix_spot),
                str(getattr(row, "source", "cboe_csv")),
                now_utc,
            )
            for row in df_spot.itertuples(index=False)
        ]

        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO vix_spot_daily (trade_date, open, high, low, vix_spot, source, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(trade_date) DO UPDATE SET
                    open = excluded.open,
                    high = excluded.high,
                    low = excluded.low,
                    vix_spot = excluded.vix_spot,
                    source = excluded.source,
                    updated_at = excluded.updated_at
                """,
                rows,
            )
        return len(rows)

    def upsert_spx_df(self, df_spx: pd.DataFrame) -> int:
        """Inserta o actualiza cierres diarios oficiales del S&P 500 (SPX)."""
        if df_spx.empty:
            return 0

        now_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
        rows = [
            (
                str(row.trade_date),
                float(row.spx_close),
                str(getattr(row, "source", "yahoo_v8")),
                now_utc,
            )
            for row in df_spx.itertuples(index=False)
        ]

        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO spx_daily (trade_date, spx_close, source, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(trade_date) DO UPDATE SET
                    spx_close = excluded.spx_close,
                    source = excluded.source,
                    updated_at = excluded.updated_at
                """,
                rows,
            )
        return len(rows)

    def upsert_futures_records(self, records: list[dict[str, Any]]) -> int:
        if not records:
            return 0

        now_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
        rows = []
        for rec in records:
            contracts = rec.get("contracts", [])
            contracts_json = contracts if isinstance(contracts, str) else json.dumps(contracts)
            rows.append(
                (
                    str(rec["trade_date"]),
                    int(rec["first_month"]),
                    rec.get("m1"), rec.get("m2"), rec.get("m3"),
                    rec.get("m4"), rec.get("m5"), rec.get("m6"),
                    rec.get("m7"), rec.get("m8"), rec.get("m9"),
                    rec.get("dte_m1"), rec.get("dte_m2"),
                    float(rec["vix_30d_synthetic"]),
                    str(rec.get("interp_method", "linear_bracket")),
                    contracts_json,
                    str(rec.get("source", "volchart_io")),
                    now_utc,
                )
            )

        with self._connect() as conn:
            conn.executemany(
                """
                INSERT INTO vix_futures_sessions (
                    trade_date, first_month,
                    m1, m2, m3, m4, m5, m6, m7, m8, m9,
                    dte_m1, dte_m2, vix_30d_synthetic, interp_method,
                    contracts_json, source, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(trade_date) DO UPDATE SET
                    first_month = excluded.first_month,
                    m1 = excluded.m1, m2 = excluded.m2, m3 = excluded.m3,
                    m4 = excluded.m4, m5 = excluded.m5, m6 = excluded.m6,
                    m7 = excluded.m7, m8 = excluded.m8, m9 = excluded.m9,
                    dte_m1 = excluded.dte_m1, dte_m2 = excluded.dte_m2,
                    vix_30d_synthetic = excluded.vix_30d_synthetic,
                    interp_method = excluded.interp_method,
                    contracts_json = excluded.contracts_json,
                    source = excluded.source,
                    updated_at = excluded.updated_at
                """,
                rows,
            )
        return len(rows)

    def get_spot_dates(self, min_date: str | None = None) -> list[str]:
        with self._connect() as conn:
            if min_date is None:
                rows = conn.execute(
                    "SELECT trade_date FROM vix_spot_daily ORDER BY trade_date ASC"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT trade_date FROM vix_spot_daily WHERE trade_date >= ? ORDER BY trade_date ASC",
                    (min_date,),
                ).fetchall()
            return [str(r["trade_date"]) for r in rows]

    def get_futures_dates(self) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT trade_date FROM vix_futures_sessions ORDER BY trade_date ASC"
            ).fetchall()
            return [str(r["trade_date"]) for r in rows]

    def get_spot_df(self) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query(
                "SELECT trade_date, open, high, low, vix_spot, source, updated_at "
                "FROM vix_spot_daily ORDER BY trade_date ASC",
                conn,
            )

    def get_spx_df(self) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query(
                "SELECT trade_date, spx_close, source, updated_at "
                "FROM spx_daily ORDER BY trade_date ASC",
                conn,
            )

    def get_futures_df(self) -> pd.DataFrame:
        with self._connect() as conn:
            return pd.read_sql_query(
                "SELECT trade_date, first_month, m1, m2, m3, m4, m5, m6, m7, m8, m9, "
                "dte_m1, dte_m2, vix_30d_synthetic, interp_method, source, updated_at "
                "FROM vix_futures_sessions ORDER BY trade_date ASC",
                conn,
            )

    def set_meta(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sync_metadata (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

    def get_meta(self, key: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM sync_metadata WHERE key = ?", (key,)
            ).fetchone()
            return None if row is None else str(row["value"])

    def get_summary(self) -> dict[str, Any]:
        with self._connect() as conn:
            spot = conn.execute(
                "SELECT COUNT(*) AS n, MIN(trade_date) AS min_d, MAX(trade_date) AS max_d FROM vix_spot_daily"
            ).fetchone()
            fut = conn.execute(
                "SELECT COUNT(*) AS n, MIN(trade_date) AS min_d, MAX(trade_date) AS max_d FROM vix_futures_sessions"
            ).fetchone()
            spx = conn.execute(
                "SELECT COUNT(*) AS n, MIN(trade_date) AS min_d, MAX(trade_date) AS max_d FROM spx_daily"
            ).fetchone()
        return {
            "spot_count": int(spot["n"]),
            "spot_min_date": spot["min_d"],
            "spot_max_date": spot["max_d"],
            "futures_count": int(fut["n"]),
            "futures_min_date": fut["min_d"],
            "futures_max_date": fut["max_d"],
            "spx_count": int(spx["n"]),
            "spx_min_date": spx["min_d"],
            "spx_max_date": spx["max_d"],
            "last_sync_utc": self.get_meta("last_sync_utc"),
        }