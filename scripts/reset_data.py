"""
Reset the demo SQLite database (data/app.db) to its pristine seed state.

Usage:
    python scripts/reset_data.py

Run this before a demo so every action (cancel, refund, retry) starts from
a known clean state. Each payment plan is split into 4 installments to
mirror a Buy-Now-Pay-Later (BNPL) flow.
"""

from __future__ import annotations

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.normpath(os.path.join(_HERE, ".."))
sys.path.insert(0, _ROOT)

import db  # noqa: E402

ORDERS_SEED = {
    "ORD-1001": {
        "order_id": "ORD-1001",
        "customer": "Anjali Singh",
        "email": "anjali@example.com",
        "items": [
            {"sku": "SKU-APL-01", "name": "Wireless Headphones", "qty": 1, "price": 2499}
        ],
        "total": 2499,
        "currency": "INR",
        "status": "shipped",
        "tracking": "BLU123456789IN",
        "carrier": "BlueDart",
        "placed_at": "2026-04-28T10:12:00Z",
        "eta": "2026-05-05",
    },
    "ORD-1002": {
        "order_id": "ORD-1002",
        "customer": "Rahul Verma",
        "email": "rahul@example.com",
        "items": [
            {"sku": "SKU-BOK-14", "name": "Data Science Handbook", "qty": 2, "price": 799}
        ],
        "total": 1598,
        "currency": "INR",
        "status": "processing",
        "tracking": None,
        "carrier": None,
        "placed_at": "2026-05-01T08:30:00Z",
        "eta": "2026-05-08",
    },
    "ORD-1003": {
        "order_id": "ORD-1003",
        "customer": "Priya Shah",
        "email": "priya@example.com",
        "items": [
            {"sku": "SKU-CLT-22", "name": "Cotton T-Shirt", "qty": 3, "price": 499}
        ],
        "total": 1497,
        "currency": "INR",
        "status": "delivered",
        "tracking": "DLV987654321IN",
        "carrier": "Delhivery",
        "placed_at": "2026-04-15T14:02:00Z",
        "eta": "2026-04-20",
    },
    "ORD-1004": {
        "order_id": "ORD-1004",
        "customer": "Vikram Patel",
        "email": "vikram@example.com",
        "items": [
            {"sku": "SKU-ELE-07", "name": "Smart Watch", "qty": 1, "price": 5999}
        ],
        "total": 5999,
        "currency": "INR",
        "status": "cancelled",
        "tracking": None,
        "carrier": None,
        "placed_at": "2026-04-29T19:45:00Z",
        "eta": None,
    },
    "ORD-1005": {
        "order_id": "ORD-1005",
        "customer": "Neha Kapoor",
        "email": "neha@example.com",
        "items": [
            {"sku": "SKU-HOM-03", "name": "Ceramic Mug Set", "qty": 1, "price": 899}
        ],
        "total": 899,
        "currency": "INR",
        "status": "out_for_delivery",
        "tracking": "ECM555444333IN",
        "carrier": "Ecom Express",
        "placed_at": "2026-04-30T11:20:00Z",
        "eta": "2026-05-03",
    },
}


def _bnpl_plan(total: int, due_dates: list, paid_through: int = 0,
               first_txn_ref: str = "TXN-PLACEHOLDER") -> list:
    """Split `total` into 4 installments. The first `paid_through` are captured."""
    base = total // 4
    last = total - base * 3
    amounts = [base, base, base, last]
    plan = []
    for i, amt in enumerate(amounts):
        seq = i + 1
        if seq <= paid_through:
            plan.append({
                "seq": seq,
                "amount": amt,
                "due_date": due_dates[i],
                "status": "captured",
                "txn_ref": first_txn_ref if seq == 1 else f"AUTO-{seq:02d}",
                "paid_at": due_dates[i] + "T09:00:00Z",
            })
        elif seq == paid_through + 1:
            plan.append({
                "seq": seq,
                "amount": amt,
                "due_date": due_dates[i],
                "status": "pending",
                "txn_ref": None,
                "paid_at": None,
            })
        else:
            plan.append({
                "seq": seq,
                "amount": amt,
                "due_date": due_dates[i],
                "status": "scheduled",
                "txn_ref": None,
                "paid_at": None,
            })
    return plan


PAYMENTS_SEED = {
    # 1 of 4 captured, plan active
    "PAY-2001": {
        "payment_id": "PAY-2001",
        "order_id": "ORD-1001",
        "amount": 2499,
        "currency": "INR",
        "method": "UPI",
        "status": "captured",
        "txn_ref": "UPI-8876-AXIS",
        "paid_at": "2026-04-28T10:12:30Z",
        "plan": "4-installments",
        "installments": _bnpl_plan(
            2499,
            ["2026-04-28", "2026-05-12", "2026-05-26", "2026-06-09"],
            paid_through=1,
            first_txn_ref="UPI-8876-AXIS",
        ),
        "refund": None,
    },
    # First installment failed → top-level pending → great for retry demo
    "PAY-2002": {
        "payment_id": "PAY-2002",
        "order_id": "ORD-1002",
        "amount": 1598,
        "currency": "INR",
        "method": "Credit Card",
        "status": "pending",
        "txn_ref": "CC-1122-HDFC",
        "paid_at": None,
        "plan": "4-installments",
        "installments": _bnpl_plan(
            1598,
            ["2026-05-01", "2026-05-15", "2026-05-29", "2026-06-12"],
            paid_through=0,
            first_txn_ref="CC-1122-HDFC",
        ),
        "refund": None,
    },
    # All 4 captured → plan completed
    "PAY-2003": {
        "payment_id": "PAY-2003",
        "order_id": "ORD-1003",
        "amount": 1497,
        "currency": "INR",
        "method": "NetBanking",
        "status": "captured",
        "txn_ref": "NB-3344-SBI",
        "paid_at": "2026-04-15T14:03:00Z",
        "plan": "4-installments",
        "installments": _bnpl_plan(
            1497,
            ["2026-04-15", "2026-04-29", "2026-05-13", "2026-05-27"],
            paid_through=4,
            first_txn_ref="NB-3344-SBI",
        ),
        "refund": None,
    },
    # Refunded after first installment captured
    "PAY-2004": {
        "payment_id": "PAY-2004",
        "order_id": "ORD-1004",
        "amount": 5999,
        "currency": "INR",
        "method": "Credit Card",
        "status": "refunded",
        "txn_ref": "CC-5566-ICICI",
        "paid_at": "2026-04-29T19:46:00Z",
        "plan": "4-installments",
        "installments": _bnpl_plan(
            5999,
            ["2026-04-29", "2026-05-13", "2026-05-27", "2026-06-10"],
            paid_through=1,
            first_txn_ref="CC-5566-ICICI",
        ),
        "refund": {
            "refund_id": "RFD-9001",
            "amount": 5999,
            "status": "completed",
            "refunded_at": "2026-04-30T09:00:00Z",
        },
    },
    # 1 of 4 captured
    "PAY-2005": {
        "payment_id": "PAY-2005",
        "order_id": "ORD-1005",
        "amount": 899,
        "currency": "INR",
        "method": "Wallet",
        "status": "captured",
        "txn_ref": "WLT-7788-PAYTM",
        "paid_at": "2026-04-30T11:20:45Z",
        "plan": "4-installments",
        "installments": _bnpl_plan(
            899,
            ["2026-04-30", "2026-05-14", "2026-05-28", "2026-06-11"],
            paid_through=1,
            first_txn_ref="WLT-7788-PAYTM",
        ),
        "refund": None,
    },
}


def main() -> int:
    db.reset_with(ORDERS_SEED, PAYMENTS_SEED)
    print(f"SQLite DB reset: {db.get_db_path()}")
    print(f"  orders:   {len(ORDERS_SEED)}")
    print(f"  payments: {len(PAYMENTS_SEED)} BNPL plans, 4 installments each")
    print("Seed state restored. data/faq.txt is read-only and was not touched.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
