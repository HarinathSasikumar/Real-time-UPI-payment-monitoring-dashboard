"""
Undo Transaction Routes
POST /api/transaction/<tx_id>/undo   — Cancel a PENDING transaction (10s window)
GET  /api/transaction/<tx_id>/status — Poll status + remaining undo seconds
POST /api/transaction/<tx_id>/finalize — Manually finalise PENDING → SUCCESS
"""
from flask import Blueprint, request, jsonify
from datetime import datetime, timezone as tz
from models.transaction import transaction_to_dict

undo_bp = Blueprint("undo_bp", __name__)

db       = None
socketio = None


def init_undo_routes(database, sio):
    global db, socketio
    db       = database
    socketio = sio


# ─────────────────────────────────────────────────────────────────────────────
# GET /api/transaction/<tx_id>/status
# ─────────────────────────────────────────────────────────────────────────────
@undo_bp.route("/api/transaction/<tx_id>/status", methods=["GET"])
def transaction_status(tx_id):
    """
    Returns the current status and undo window information.
    Response includes:
      - status: PENDING | SUCCESS | FAILED | CANCELLED
      - undo_allowed: bool
      - undo_seconds_remaining: int (0 if expired)
      - risk_score, risk_level, receiver_tag
    """
    tx = db["transactions"].find_one({"transaction_id": tx_id})
    if not tx:
        return jsonify({"error": "Transaction not found."}), 404

    now          = datetime.now(tz.utc)
    undo_exp     = tx.get("undo_expires_at")
    status       = tx.get("status", "UNKNOWN")

    # Normalize undo_expires_at
    if isinstance(undo_exp, str):
        try:
            undo_exp = datetime.fromisoformat(undo_exp)
        except Exception:
            undo_exp = None
    if undo_exp and undo_exp.tzinfo is None:
        import pytz
        undo_exp = undo_exp.replace(tzinfo=tz.utc)

    secs_left    = 0
    undo_allowed = False
    if status == "PENDING" and undo_exp and now < undo_exp:
        secs_left    = max(0, int((undo_exp - now).total_seconds()))
        undo_allowed = True

    tx_serial = transaction_to_dict(tx)

    return jsonify({
        "transaction_id":        tx_id,
        "status":                status,
        "undo_allowed":          undo_allowed,
        "undo_seconds_remaining":secs_left,
        "amount":                tx.get("amount", 0),
        "receiver_name":         tx.get("receiver_name", ""),
        "receiver_account":      tx.get("receiver_account", ""),
        "payment_type":          tx.get("payment_type", ""),
        "category":              tx.get("category", "transfer"),
        "risk_score":            tx.get("risk_score", 0),
        "risk_level":            tx.get("risk_level", "low"),
        "receiver_tag":          tx.get("receiver_tag", "unknown"),
        "is_flagged":            tx.get("is_flagged", False),
        "fraud_reasons":         tx.get("fraud_reasons", []),
        "transaction":           tx_serial,
    }), 200


# ─────────────────────────────────────────────────────────────────────────────
# POST /api/transaction/<tx_id>/undo
# ─────────────────────────────────────────────────────────────────────────────
@undo_bp.route("/api/transaction/<tx_id>/undo", methods=["POST"])
def undo_transaction(tx_id):
    """
    Cancel a PENDING transaction within the 10-second undo window.
    Refunds the deducted amount to the sender's balance.
    Emits WebSocket events: transaction_cancelled, balance_update.
    """
    txn_col  = db["transactions"]
    user_col = db["users"]

    tx = txn_col.find_one({"transaction_id": tx_id})
    if not tx:
        return jsonify({"error": "Transaction not found."}), 404

    status = tx.get("status", "UNKNOWN")

    if status == "CANCELLED":
        return jsonify({"error": "Transaction is already cancelled."}), 409
    if status != "PENDING":
        return jsonify({
            "error":  f"Transaction cannot be undone because it is already '{status}'.",
            "status": status,
        }), 409

    # ── Check undo window ─────────────────────────────────────────────────────
    now      = datetime.now(tz.utc)
    undo_exp = tx.get("undo_expires_at")

    if isinstance(undo_exp, str):
        try:
            undo_exp = datetime.fromisoformat(undo_exp)
        except Exception:
            undo_exp = None
    if undo_exp and undo_exp.tzinfo is None:
        undo_exp = undo_exp.replace(tzinfo=tz.utc)

    if not undo_exp or now >= undo_exp:
        return jsonify({
            "error":   "Undo window has expired. Transaction cannot be cancelled.",
            "expired": True,
            "status":  status,
        }), 409

    # ── Cancel transaction ────────────────────────────────────────────────────
    txn_col.update_one(
        {"transaction_id": tx_id},
        {"$set": {"status": "CANCELLED"}}
    )

    # ── Refund balance ────────────────────────────────────────────────────────
    sender_account = tx.get("sender_account", "")
    amount         = tx.get("amount", 0.0)
    user           = user_col.find_one({"account_number": sender_account})
    if user:
        new_balance = round(user.get("balance", 0.0) + amount, 2)
        user_col.update_one(
            {"account_number": sender_account},
            {"$set": {"balance": new_balance}}
        )
    else:
        new_balance = None

    # ── Emit WebSocket events ─────────────────────────────────────────────────
    tx_serial = transaction_to_dict({**tx, "status": "CANCELLED"})
    socketio.emit("transaction_cancelled", {
        "transaction_id": tx_id,
        "account_number": sender_account,
        "amount_refunded":amount,
        "balance":        new_balance,
        "transaction":    tx_serial,
    })
    if new_balance is not None:
        socketio.emit("balance_update", {
            "account_number": sender_account,
            "balance":        new_balance,
            "timestamp":      now.isoformat(),
        })

    return jsonify({
        "message":        "Transaction cancelled successfully. Amount has been refunded.",
        "transaction_id": tx_id,
        "status":         "CANCELLED",
        "amount_refunded":amount,
        "balance":        new_balance,
        "transaction":    tx_serial,
    }), 200


# ─────────────────────────────────────────────────────────────────────────────
# POST /api/transaction/<tx_id>/finalize
# ─────────────────────────────────────────────────────────────────────────────
@undo_bp.route("/api/transaction/<tx_id>/finalize", methods=["POST"])
def finalize_transaction(tx_id):
    """
    Manually finalise a PENDING transaction → SUCCESS.
    Useful if the frontend wants to confirm immediately without waiting 10s.
    """
    txn_col = db["transactions"]
    tx      = txn_col.find_one({"transaction_id": tx_id})
    if not tx:
        return jsonify({"error": "Transaction not found."}), 404

    status = tx.get("status", "UNKNOWN")
    if status != "PENDING":
        return jsonify({
            "error":  f"Transaction is already '{status}' and cannot be finalised.",
            "status": status,
        }), 409

    txn_col.update_one(
        {"transaction_id": tx_id},
        {"$set": {"status": "SUCCESS"}}
    )

    tx_serial = transaction_to_dict({**tx, "status": "SUCCESS"})
    socketio.emit("transaction_finalized", {
        "transaction_id": tx_id,
        "status":         "SUCCESS",
        "account_number": tx.get("sender_account", ""),
        "transaction":    tx_serial,
    })

    return jsonify({
        "message":        "Transaction finalised successfully.",
        "transaction_id": tx_id,
        "status":         "SUCCESS",
        "transaction":    tx_serial,
    }), 200
