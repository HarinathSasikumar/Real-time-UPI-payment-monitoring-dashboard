"""
routes/webhook_routes.py
────────────────────────
Automatic Transaction Detection Endpoints
────────────────────────────────────────────────────────────────────────
POST /api/webhook/upi           — UPI payment gateway callback (bank → system)
POST /api/sms/parse             — forward a bank SMS; auto-creates transaction
POST /api/automonitor           — enable/disable auto background monitoring
GET  /api/balance/<acct>        — real-time balance for an account
GET  /api/live-status/<acct>    — connection health + last activity
"""
import logging
from datetime import datetime, timezone
from flask import Blueprint, request, jsonify
from services.sms_parser import parse_sms, extract_available_balance
from services.bank_feed  import set_auto_monitor

logger   = logging.getLogger(__name__)
webhook_bp = Blueprint("webhook_bp", __name__)

db       = None
socketio = None


def init_webhook_routes(database, sio):
    global db, socketio
    db       = database
    socketio = sio


# ── POST /api/webhook/upi ─────────────────────────────────────────────────────
@webhook_bp.route("/api/webhook/upi", methods=["POST"])
def upi_webhook():
    """
    Simulates a real UPI payment-gateway webhook.

    Real-world: When you pay via Google Pay / PhonePe / BHIM, the bank sends
    a POST to this URL with the transaction details. The system then:
      1. Looks up the sender by account_number OR upi_id
      2. Runs the full pipeline (fraud detection, balance update, SMS, WS emit)

    Accepts either JSON or form data.
    Required: one of [account_number | upi_id], plus amount.
    Optional: receiver_name, receiver_account, payment_type, status,
              transaction_id, description, channel, location
    """
    data = request.get_json(silent=True) or request.form.to_dict()

    # ── Resolve user by account_number OR upi_id ───────────────────────────
    user = None
    acct = str(data.get("account_number", "")).strip()
    upi  = str(data.get("upi_id",         "")).strip()

    if acct:
        user = db["users"].find_one({"account_number": acct})
    if not user and upi:
        user = db["users"].find_one({"upi_id": upi})

    if not user:
        return jsonify({
            "error":   "No registered account matched the provided account_number or upi_id.",
            "hint":    "Register at /api/register first.",
        }), 404

    if user.get("is_frozen", False):
        return jsonify({"error": "Account is frozen.", "is_frozen": True}), 403

    # ── Validate amount ────────────────────────────────────────────────────
    try:
        amount = float(data.get("amount", 0))
        if amount <= 0:
            raise ValueError()
    except (ValueError, TypeError):
        return jsonify({"error": "Valid positive amount required."}), 400

    # ── Build transaction ──────────────────────────────────────────────────
    from routes.transaction_routes import _process_transaction

    result = _process_transaction(
        sender_account   = user["account_number"],
        receiver_name    = str(data.get("receiver_name",    "UPI Payee")).strip() or "UPI Payee",
        receiver_account = str(data.get("receiver_account", upi or "unknown@upi")).strip(),
        amount           = amount,
        payment_type     = str(data.get("payment_type",     "UPI")).upper(),
        status           = str(data.get("status",           "SUCCESS")).upper(),
        description      = str(data.get("description",      "Auto-detected UPI transaction")),
        transaction_id   = data.get("transaction_id"),
        channel          = data.get("channel",  "UPI Webhook"),
        location         = data.get("location", ""),
        user             = user,
    )

    return jsonify({
        "message":    "Transaction auto-detected and recorded.",
        "source":     "upi_webhook",
        "transaction": result["tx"],
        "is_flagged":  result["is_flagged"],
        "balance":     result["balance"],
    }), 201


# ── POST /api/sms/parse ───────────────────────────────────────────────────────
@webhook_bp.route("/api/sms/parse", methods=["POST"])
def parse_bank_sms():
    """
    Paste a bank debit SMS → auto-creates transaction if parseable.

    Body (JSON):  { "sms_text": "...", "account_number": "..." }
      OR          { "sms_text": "...", "upi_id": "..." }
    """
    data     = request.get_json(silent=True) or {}
    sms_text = str(data.get("sms_text", "")).strip()

    if not sms_text:
        return jsonify({"error": "sms_text is required."}), 400

    # Resolve user
    user = None
    acct = str(data.get("account_number", "")).strip()
    upi  = str(data.get("upi_id",         "")).strip()

    if acct:
        user = db["users"].find_one({"account_number": acct})
    if not user and upi:
        user = db["users"].find_one({"upi_id": upi})

    if not user:
        return jsonify({"error": "Account not found. Register first."}), 404

    # Parse SMS
    parsed = parse_sms(sms_text, account_hint=acct or upi)
    if not parsed:
        return jsonify({
            "error":   "SMS does not look like a debit transaction.",
            "tip":     "Make sure the SMS contains 'debited', an amount (Rs./INR), and optionally a UPI ID.",
        }), 422

    if user.get("is_frozen", False):
        return jsonify({"error": "Account is frozen — transaction rejected."}), 403

    from routes.transaction_routes import _process_transaction

    # Extract the real Available Balance from the SMS if present
    real_balance = parsed.get("available_balance")

    result = _process_transaction(
        sender_account   = user["account_number"],
        receiver_name    = parsed["receiver_name"],
        receiver_account = parsed["receiver_account"],
        amount           = parsed["amount"],
        payment_type     = parsed["payment_type"],
        status           = "SUCCESS",
        description      = parsed["description"],
        transaction_id   = parsed.get("transaction_id"),
        channel          = "SMS Auto-Parse",
        location         = "",
        user             = user,
        bank_balance     = real_balance,
    )

    return jsonify({
        "message":           "SMS parsed and transaction recorded automatically.",
        "parsed":            parsed,
        "transaction":       result["tx"],
        "is_flagged":        result["is_flagged"],
        "balance":           result["balance"],
        "balance_from_bank": real_balance is not None,
    }), 201


# ── POST /api/automonitor ─────────────────────────────────────────────────────
@webhook_bp.route("/api/automonitor", methods=["POST"])
def toggle_auto_monitor():
    """
    Enable or disable real-time auto background monitoring for an account.

    Body: { "account_number": "...", "enabled": true/false }
    """
    data    = request.get_json(silent=True) or {}
    acct    = str(data.get("account_number", "")).strip()
    enabled = bool(data.get("enabled", True))

    if not acct:
        return jsonify({"error": "account_number required."}), 400

    user = db["users"].find_one({"account_number": acct})
    if not user:
        return jsonify({"error": "User not found."}), 404

    set_auto_monitor(acct, enabled)

    state = "enabled" if enabled else "disabled"
    return jsonify({
        "message":      f"Auto-monitoring {state} for account {acct[-4:]}.",
        "auto_monitor": enabled,
    }), 200


# ── GET /api/balance/<account_number> ─────────────────────────────────────────
@webhook_bp.route("/api/balance/<account_number>", methods=["GET"])
def get_balance(account_number):
    """Return current real-time balance for an account."""
    user = db["users"].find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "User not found."}), 404

    # Push a fresh balance event over WebSocket too
    balance = user.get("balance", 0.0)
    if socketio:
        socketio.emit("balance_update", {
            "account_number": account_number,
            "balance":        balance,
            "timestamp":      datetime.now(timezone.utc).isoformat(),
        })

    return jsonify({
        "account_number": account_number,
        "balance":        balance,
        "is_frozen":      user.get("is_frozen", False),
        "auto_monitor":   user.get("auto_monitor", False),
        "timestamp":      datetime.now(timezone.utc).isoformat(),
    }), 200


# ── GET /api/live-status/<account_number> ─────────────────────────────────────
@webhook_bp.route("/api/live-status/<account_number>", methods=["GET"])
def live_status(account_number):
    """Live health status for monitoring dashboard."""
    user = db["users"].find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "User not found."}), 404

    txn_col = db["transactions"]
    total   = txn_col.count_documents({"sender_account": account_number})
    flagged = txn_col.count_documents({"sender_account": account_number, "is_flagged": True})

    # Last transaction timestamp
    last_tx = None
    cursor  = txn_col.find({"sender_account": account_number}).sort("timestamp", -1).limit(1)
    for tx in cursor:
        ts = tx.get("timestamp")
        if hasattr(ts, "isoformat"):
            last_tx = ts.isoformat()
        elif isinstance(ts, str):
            last_tx = ts

    return jsonify({
        "account_number":       account_number,
        "balance":              user.get("balance", 0.0),
        "is_frozen":            user.get("is_frozen", False),
        "auto_monitor":         user.get("auto_monitor", False),
        "monitoring_enabled":   user.get("monitoring_enabled", True),
        "total_transactions":   total,
        "flagged_transactions": flagged,
        "last_transaction_at":  last_tx,
        "server_time":          datetime.now(timezone.utc).isoformat(),
    }), 200


# ── POST /api/sms/balance-sync ────────────────────────────────────────────────
@webhook_bp.route("/api/sms/balance-sync", methods=["POST"])
def sms_balance_sync():
    """
    Paste ANY bank SMS (credit, debit, balance enquiry, mini-statement) to
    extract and sync the real 'Avl Bal' automatically.

    This is the primary endpoint for keeping dashboard balance in sync with
    the user's actual bank account without any manual number entry.

    Body: { "sms_text": "...", "account_number": "..." }
      OR  { "sms_text": "...", "upi_id": "..." }
    """
    data     = request.get_json(silent=True) or {}
    sms_text = str(data.get("sms_text", "")).strip()

    if not sms_text:
        return jsonify({"error": "sms_text is required."}), 400

    # Resolve user
    user = None
    acct = str(data.get("account_number", "")).strip()
    upi  = str(data.get("upi_id", "")).strip()

    if acct:
        user = db["users"].find_one({"account_number": acct})
    if not user and upi:
        user = db["users"].find_one({"upi_id": upi})

    if not user:
        return jsonify({"error": "Account not found. Register first."}), 404

    # Extract the real available balance from this SMS
    real_balance = extract_available_balance(sms_text)

    if real_balance is None:
        return jsonify({
            "error": "Could not find 'Avl Bal' in this SMS.",
            "tip":   "Make sure the SMS contains the available balance e.g. 'Avl Bal Rs.49,500.00'. "
                     "All Indian bank transaction SMSes include this.",
        }), 422

    # Save the real balance to the database
    db["users"].update_one(
        {"account_number": user["account_number"]},
        {"$set": {
            "balance":              real_balance,
            "last_balance_source":  "bank_sms",
            "last_balance_updated": datetime.now(timezone.utc).isoformat(),
        }}
    )

    logger.info(f"[SMS Sync] Real balance updated: {user['account_number']} → ₹{real_balance:,.2f}")

    # Broadcast to dashboard via WebSocket — balance updates instantly
    socketio.emit("balance_update", {
        "account_number": user["account_number"],
        "balance":        real_balance,
        "source":         "bank_sms",      # dashboard can show "✅ From Bank"
        "timestamp":      datetime.now(timezone.utc).isoformat(),
    })

    return jsonify({
        "message":      f"Real bank balance ₹{real_balance:,.2f} synced from SMS.",
        "balance":      real_balance,
        "source":       "bank_sms",
        "sms_snippet":  sms_text[:80] + ("..." if len(sms_text) > 80 else ""),
    }), 200
