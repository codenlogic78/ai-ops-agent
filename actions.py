"""
Simulated operational actions.

These functions read/write the SQLite database under `data/app.db` to mimic
backend APIs such as order lookup, cancellation, refund initiation, and
payment retry. They are intentionally safe and idempotent-ish for demo
purposes.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import db


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _norm_id(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    return value.strip().upper().replace(" ", "-").replace("_", "-")


# ---------- Read actions ---------- #
def get_order(order_id: str) -> Dict[str, Any]:
    order_id = _norm_id(order_id) or ""
    order = db.get_order(order_id)
    if not order:
        return {"ok": False, "error": f"Order {order_id} not found."}
    return {"ok": True, "order": order}


def get_payment(payment_id: Optional[str] = None, order_id: Optional[str] = None) -> Dict[str, Any]:
    payment_id = _norm_id(payment_id)
    order_id = _norm_id(order_id)

    if payment_id:
        p = db.get_payment_by_id(payment_id)
        if p:
            return {"ok": True, "payment": p}

    if order_id:
        p = db.get_payment_by_order(order_id)
        if p:
            return {"ok": True, "payment": p}
        return {"ok": False, "error": f"No payment found for order {order_id}."}

    return {"ok": False, "error": "Provide a payment_id or order_id."}


# ---------- Write (simulated) actions ---------- #
def cancel_order(order_id: str) -> Dict[str, Any]:
    order_id = _norm_id(order_id) or ""
    order = db.get_order(order_id)
    if not order:
        return {"ok": False, "error": f"Order {order_id} not found."}

    status = order.get("status")
    if status in ("cancelled", "delivered"):
        return {"ok": False, "error": f"Order {order_id} is already {status}; cannot cancel."}
    if status in ("shipped", "out_for_delivery"):
        return {
            "ok": False,
            "error": (
                f"Order {order_id} is {status}. Refuse delivery or initiate a return "
                "after it arrives."
            ),
        }

    order["status"] = "cancelled"
    order["cancelled_at"] = _now_iso()
    db.upsert_order(order)

    refund = initiate_refund(order_id=order_id, reason="Order cancelled by customer")
    return {
        "ok": True,
        "message": f"Order {order_id} cancelled.",
        "order": order,
        "refund": refund,
    }


def initiate_refund(order_id: str, reason: str = "Customer request") -> Dict[str, Any]:
    order_id = _norm_id(order_id) or ""
    target = db.get_payment_by_order(order_id)
    if not target:
        return {"ok": False, "error": f"No payment found for order {order_id}."}

    if target.get("status") != "captured":
        return {
            "ok": False,
            "error": f"Payment for {order_id} is '{target.get('status')}'; nothing to refund.",
        }

    refund = {
        "refund_id": f"RFD-{uuid.uuid4().hex[:6].upper()}",
        "amount": target["amount"],
        "status": "initiated",
        "reason": reason,
        "refunded_at": _now_iso(),
    }
    target["status"] = "refunded"
    target["refund"] = refund
    db.upsert_payment(target)

    return {"ok": True, "message": f"Refund initiated for {order_id}.", "refund": refund}


def retry_payment(payment_id: Optional[str] = None, order_id: Optional[str] = None) -> Dict[str, Any]:
    payment_id = _norm_id(payment_id)
    order_id = _norm_id(order_id)

    target: Optional[Dict[str, Any]] = None
    if payment_id:
        target = db.get_payment_by_id(payment_id)
    if not target and order_id:
        target = db.get_payment_by_order(order_id)

    if not target:
        return {"ok": False, "error": "Payment not found."}

    target_key = target["payment_id"]
    if target.get("status") == "captured":
        return {"ok": False, "error": f"Payment {target_key} is already captured."}
    if target.get("status") == "refunded":
        return {"ok": False, "error": f"Payment {target_key} was refunded; cannot retry."}

    # Simulate a successful retry
    new_ref = f"RETRY-{uuid.uuid4().hex[:6].upper()}"
    now = _now_iso()
    target["status"] = "captured"
    target["paid_at"] = now
    target["txn_ref"] = new_ref

    # If this is a BNPL plan, flip the next pending installment too
    for inst in target.get("installments") or []:
        if inst.get("status") == "pending":
            inst["status"] = "captured"
            inst["txn_ref"] = new_ref
            inst["paid_at"] = now
            break

    db.upsert_payment(target)
    return {"ok": True, "message": f"Payment {target_key} retried successfully.", "payment": target}


# ---------- Convenience formatting ---------- #
def format_order(order: Dict[str, Any]) -> str:
    items = ", ".join(f"{it['qty']}x {it['name']}" for it in order.get("items", []))
    parts = [
        f"**Order {order['order_id']}** — {order['status'].replace('_', ' ').title()}",
        f"Customer: {order.get('customer')} ({order.get('email')})",
        f"Items: {items}",
        f"Total: {order.get('currency', 'INR')} {order.get('total')}",
    ]
    if order.get("tracking"):
        parts.append(f"Tracking: {order['tracking']} via {order.get('carrier')}")
    if order.get("eta"):
        parts.append(f"ETA: {order['eta']}")
    return "\n".join(parts)


def format_payment(payment: Dict[str, Any]) -> str:
    parts = [
        f"**Payment {payment['payment_id']}** — {payment['status'].title()}",
        f"Order: {payment.get('order_id')}",
        f"Amount: {payment.get('currency', 'INR')} {payment.get('amount')} via {payment.get('method')}",
    ]
    if payment.get("plan"):
        parts.append(f"Plan: {payment['plan']}")
    if payment.get("txn_ref"):
        parts.append(f"Txn Ref: {payment['txn_ref']}")
    if payment.get("paid_at"):
        parts.append(f"Paid at: {payment['paid_at']}")

    installments = payment.get("installments") or []
    if installments:
        captured = sum(1 for i in installments if i.get("status") == "captured")
        parts.append(f"\nInstallments ({captured}/{len(installments)} captured):")
        ladder_lines = ["```"]
        for inst in installments:
            mark = {
                "captured": "✓",
                "pending": "!",
                "scheduled": "·",
                "failed": "✗",
            }.get(inst.get("status"), "·")
            ladder_lines.append(
                f"{mark} #{inst['seq']}  {payment.get('currency', 'INR')} "
                f"{inst['amount']:>6}  due {inst['due_date']:<10}  [{inst['status']}]"
            )
        ladder_lines.append("```")
        parts.append("\n".join(ladder_lines))

    if payment.get("refund"):
        r = payment["refund"]
        parts.append(f"\nRefund: {r.get('refund_id')} — {r.get('status')} ({r.get('amount')})")
    return "\n".join(parts)


if __name__ == "__main__":
    print(get_order("ORD-1001"))
    print(get_payment(order_id="ORD-1002"))
