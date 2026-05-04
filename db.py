"""
SQLite-backed data layer for orders and payments.

Exposes the same dict-shaped interface that the original JSON helpers
provided, so `actions.py` doesn't have to care about the storage backend.

Schema:
    orders(order_id PK, data_json)
    payments(payment_id PK, order_id, data_json)

We store the bulk of the record as JSON inside the row to keep the schema
flat for the demo while still giving us a real database for queries,
indexing, and transactions. In production you would normalize this into
proper columns + an installments table, but this keeps the migration
contained.
"""

from __future__ import annotations

import json
import os
import sqlite3
from typing import Any, Dict, Optional

_HERE = os.path.dirname(os.path.abspath(__file__))
_DB_PATH = os.path.join(_HERE, "data", "app.db")


def get_db_path() -> str:
    return _DB_PATH


def _connect(path: Optional[str] = None) -> sqlite3.Connection:
    db_path = path or _DB_PATH
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_schema(conn: Optional[sqlite3.Connection] = None) -> None:
    own = conn is None
    conn = conn or _connect()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS orders (
                order_id   TEXT PRIMARY KEY,
                status     TEXT NOT NULL,
                data_json  TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS payments (
                payment_id TEXT PRIMARY KEY,
                order_id   TEXT NOT NULL,
                status     TEXT NOT NULL,
                data_json  TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_payments_order ON payments(order_id);
            """
        )
        conn.commit()
    finally:
        if own:
            conn.close()


# ---------- Orders ---------- #
def get_order(order_id: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT data_json FROM orders WHERE order_id = ?", (order_id,)
        ).fetchone()
        return json.loads(row["data_json"]) if row else None


def upsert_order(order: Dict[str, Any]) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO orders(order_id, status, data_json) VALUES(?,?,?) "
            "ON CONFLICT(order_id) DO UPDATE SET status=excluded.status, "
            "data_json=excluded.data_json",
            (order["order_id"], order.get("status", "unknown"), json.dumps(order)),
        )
        conn.commit()


def all_orders() -> Dict[str, Dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute("SELECT order_id, data_json FROM orders").fetchall()
        return {r["order_id"]: json.loads(r["data_json"]) for r in rows}


# ---------- Payments ---------- #
def get_payment_by_id(payment_id: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT data_json FROM payments WHERE payment_id = ?", (payment_id,)
        ).fetchone()
        return json.loads(row["data_json"]) if row else None


def get_payment_by_order(order_id: str) -> Optional[Dict[str, Any]]:
    with _connect() as conn:
        row = conn.execute(
            "SELECT data_json FROM payments WHERE order_id = ? LIMIT 1", (order_id,)
        ).fetchone()
        return json.loads(row["data_json"]) if row else None


def upsert_payment(payment: Dict[str, Any]) -> None:
    with _connect() as conn:
        conn.execute(
            "INSERT INTO payments(payment_id, order_id, status, data_json) "
            "VALUES(?,?,?,?) "
            "ON CONFLICT(payment_id) DO UPDATE SET status=excluded.status, "
            "order_id=excluded.order_id, data_json=excluded.data_json",
            (
                payment["payment_id"],
                payment["order_id"],
                payment.get("status", "unknown"),
                json.dumps(payment),
            ),
        )
        conn.commit()


def all_payments() -> Dict[str, Dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute("SELECT payment_id, data_json FROM payments").fetchall()
        return {r["payment_id"]: json.loads(r["data_json"]) for r in rows}


# ---------- Bulk ops (used by reset script) ---------- #
def reset_with(orders: Dict[str, Dict[str, Any]],
               payments: Dict[str, Dict[str, Any]]) -> None:
    """Drop and reseed all tables."""
    with _connect() as conn:
        conn.executescript("DROP TABLE IF EXISTS orders; DROP TABLE IF EXISTS payments;")
        conn.commit()
        init_schema(conn)
        for o in orders.values():
            conn.execute(
                "INSERT INTO orders(order_id, status, data_json) VALUES(?,?,?)",
                (o["order_id"], o.get("status", "unknown"), json.dumps(o)),
            )
        for p in payments.values():
            conn.execute(
                "INSERT INTO payments(payment_id, order_id, status, data_json) "
                "VALUES(?,?,?,?)",
                (
                    p["payment_id"],
                    p["order_id"],
                    p.get("status", "unknown"),
                    json.dumps(p),
                ),
            )
        conn.commit()


# Initialize schema on import so the first action call doesn't fail
init_schema()


if __name__ == "__main__":
    print(f"DB path: {_DB_PATH}")
    print(f"Orders:   {len(all_orders())}")
    print(f"Payments: {len(all_payments())}")
