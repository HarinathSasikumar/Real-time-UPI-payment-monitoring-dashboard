"""
Transaction Routes — Enhanced
POST /api/transaction              — submit a new transaction
GET  /api/transactions/<acct>      — get all transactions for a user
GET  /api/transaction/<tx_id>      — get single transaction detail
POST /api/simulate                 — simulate a random transaction (demo)
POST /api/simulate/burst           — simulate 5 rapid transactions (stress test)
GET  /api/notifications/<acct>     — get SMS notification inbox
"""
import random
import string
from flask import Blueprint, request, jsonify
from models.transaction import create_transaction, transaction_to_dict
from services.fraud_detection import FraudDetector
from services.notification import send_sms

txn_bp = Blueprint("txn_bp", __name__)

db       = None
socketio = None

RECEIVER_POOL = [
    ("Amazon Pay",      "9876543210@okaxis"),
    ("Flipkart Pay",    "FLIPKART001234"),
    ("John Doe",        "9123456780@ybl"),
    ("Utility Bills",   "BESCOM9988776"),
    ("Swiggy Orders",   "swiggy@icici"),
    ("Netflix India",   "netflix@paytm"),
    ("Zomato",          "zomato@kotak"),
    ("IRCTC Booking",   "irctc@sbi"),
    ("Paytm Merchant",  "ptm" + "".join(random.choices(string.digits, k=6))),
    ("Unknown Vendor",  "VNDR" + "".join(random.choices(string.digits, k=6))),
]


def init_routes(database, sio):
    global db, socketio
    db       = database
    socketio = sio


# ── Shared processing pipeline ────────────────────────────────────────────────
def _process_transaction(sender_account, receiver_name, receiver_account,
                         amount, payment_type, status, description,
                         transaction_id=None, user=None,
                         channel=None, location=None, bank_balance=None):
    """
    build → fraud-check → update balance → persist → update receivers → SMS → WS emit
    Returns {"tx": ..., "is_flagged": bool, "reasons": [...]}
    """
    user_col = db["users"]
    txn_col  = db["transactions"]

    if user is None:
        user = user_col.find_one({"account_number": sender_account}) or {}

    # ── Deduct balance (only for SUCCESS debits) ──────────────────────────────
    current_balance = user.get("balance", 0.0)
    balance_after   = None
    is_verified     = False

    if status.upper() == "SUCCESS":
        # If bank_balance is provided (Authoritative Sync), use it directly.
        # Otherwise, calculate locally (Estimated Sync).
        if bank_balance is not None:
            balance_after = float(bank_balance)
            is_verified   = True
        else:
            balance_after = max(0.0, current_balance - amount)
            is_verified   = False

        user_col.update_one(
            {"account_number": sender_account},
            {"$set": {
                "balance":             balance_after,
                "is_verified_balance": is_verified,
                "last_sync_source":    "bank_sms" if is_verified else "local_calc"
            }}
        )

    tx_doc = create_transaction(
        sender_account   = sender_account,
        receiver_name    = receiver_name,
        receiver_account = receiver_account,
        amount           = amount,
        payment_type     = payment_type,
        status           = status,
        description      = description,
        transaction_id   = transaction_id,
        channel          = channel,
        location         = location,
        balance_after    = balance_after,
    )

    # Fraud detection
    detector            = FraudDetector(db)
    is_flagged, reasons = detector.analyze(tx_doc, user)
    tx_doc["is_flagged"]    = is_flagged
    tx_doc["fraud_reasons"] = reasons
    tx_doc["is_verified"]   = is_verified

    # Persist transaction
    res = txn_col.insert_one(tx_doc)
    tx_doc["_id"] = str(res.inserted_id)

    # Update known receivers
    known = user.get("known_receivers", [])
    if receiver_account not in known:
        user_col.update_one(
            {"account_number": sender_account},
            {"$addToSet": {"known_receivers": receiver_account}}
        )

    # SMS alert
    send_sms(
        phone_number  = user.get("phone_number", ""),
        transaction   = tx_doc,
        user_name     = user.get("name", "Account Holder"),
        is_fraudulent = is_flagged,
    )

    # WebSocket broadcast — new_transaction event
    tx_serial = transaction_to_dict(tx_doc)
    socketio.emit("new_transaction", {
        "transaction":    tx_serial,
        "account_number": sender_account,
        "is_flagged":     is_flagged,
        "fraud_reasons":  reasons,
        "balance":        balance_after,
        "is_verified":    is_verified,
        "risk_score":     tx_doc.get("risk_score", 0),
        "risk_level":     tx_doc.get("risk_level", "low"),
        "receiver_tag":   tx_doc.get("receiver_tag", "unknown"),
    })

    # Also emit a dedicated balance_update so every page can instantly reflect the change
    if balance_after is not None:
        from datetime import datetime, timezone as tz
        socketio.emit("balance_update", {
            "account_number": sender_account,
            "balance":        balance_after,
            "is_verified":    is_verified,
            "timestamp":      datetime.now(tz.utc).isoformat(),
        })

    return {
        "tx":          tx_serial,
        "is_flagged":  is_flagged,
        "reasons":     reasons,
        "balance":     balance_after,
        "is_verified": is_verified,
        "risk_score":  tx_doc.get("risk_score", 0),
        "risk_level":  tx_doc.get("risk_level", "low"),
        "receiver_tag":tx_doc.get("receiver_tag", "unknown"),
    }


# ── POST /api/transaction ─────────────────────────────────────────────────────
@txn_bp.route("/api/transaction", methods=["POST"])
def add_transaction():
    data = request.get_json(silent=True) or {}

    required = ["sender_account", "receiver_name", "receiver_account", "amount"]
    missing  = [f for f in required if not str(data.get(f, "")).strip()]
    if missing:
        return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

    try:
        amount = float(data["amount"])
        if amount <= 0:
            raise ValueError()
    except (ValueError, TypeError):
        return jsonify({"error": "Amount must be a positive number."}), 400

    sender = data["sender_account"].strip()
    user   = db["users"].find_one({"account_number": sender})

    if not user:
        return jsonify({
            "error":     "Sender account not registered. Only registered accounts are monitored.",
            "monitored": False,
        }), 404

    if not user.get("monitoring_enabled", True):
        return jsonify({"error": "Monitoring is disabled for this account."}), 403

    if user.get("is_frozen", False):
        return jsonify({
            "error":     "Account is frozen. All outgoing transactions are blocked.",
            "is_frozen": True,
        }), 403

    result = _process_transaction(
        sender_account   = sender,
        receiver_name    = data["receiver_name"],
        receiver_account = data["receiver_account"],
        amount           = amount,
        payment_type     = data.get("payment_type", "UPI"),
        status           = data.get("status", "SUCCESS"),
        description      = data.get("description", ""),
        transaction_id   = data.get("transaction_id"),
        channel          = data.get("channel"),
        location         = data.get("location"),
        user             = user,
    )

    return jsonify({
        "message":       "Transaction processed successfully.",
        "transaction":   result["tx"],
        "is_flagged":    result["is_flagged"],
        "fraud_reasons": result["reasons"],
        "balance":       result["balance"],
        "risk_score":    result["risk_score"],
        "risk_level":    result["risk_level"],
        "receiver_tag":  result["receiver_tag"],
        "monitored":     True,
    }), 201


# ── GET /api/transactions/<account_number> ────────────────────────────────────
@txn_bp.route("/api/transactions/<account_number>", methods=["GET"])
def get_transactions(account_number):
    user = db["users"].find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "User not found."}), 404

    page     = int(request.args.get("page", 1))
    per_page = int(request.args.get("per_page", 50))
    skip     = (page - 1) * per_page

    txn_col = db["transactions"]
    cursor  = (
        txn_col.find({"sender_account": account_number})
               .sort("timestamp", -1)
               .skip(skip)
               .limit(per_page)
    )
    total        = txn_col.count_documents({"sender_account": account_number})
    transactions = [transaction_to_dict(t) for t in cursor]

    return jsonify({
        "account_number": account_number,
        "total":          total,
        "page":           page,
        "per_page":       per_page,
        "transactions":   transactions,
        "balance":        user.get("balance", 0.0),
    }), 200


# ── GET /api/transaction/<transaction_id> ─────────────────────────────────────
@txn_bp.route("/api/transaction/<transaction_id>", methods=["GET"])
def get_transaction(transaction_id):
    tx = db["transactions"].find_one({"transaction_id": transaction_id})
    if not tx:
        return jsonify({"error": "Transaction not found."}), 404
    return jsonify(transaction_to_dict(tx)), 200


# ── POST /api/simulate ────────────────────────────────────────────────────────
@txn_bp.route("/api/simulate", methods=["POST"])
def simulate_transaction():
    """Generate a random transaction for the registered account (demo mode)."""
    data           = request.get_json(silent=True) or {}
    account_number = data.get("account_number", "").strip()

    user = db["users"].find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "Account not registered. Please register first."}), 404

    if user.get("is_frozen", False):
        return jsonify({"error": "Account is frozen — simulation blocked."}), 403

    rname, racct = random.choice(RECEIVER_POOL)
    amount       = round(random.uniform(200, 130000), 2)
    ptype        = random.choice(["UPI", "NET_BANKING", "CARD", "IMPS", "RTGS"])
    status       = random.choices(
        ["SUCCESS", "PENDING", "FAILED"],
        weights=[70, 20, 10]
    )[0]

    result = _process_transaction(
        sender_account   = account_number,
        receiver_name    = rname,
        receiver_account = racct,
        amount           = amount,
        payment_type     = ptype,
        status           = status,
        description      = "Simulated transaction",
        user             = user,
    )

    return jsonify({
        "message":       "Simulated transaction added.",
        "transaction":   result["tx"],
        "is_flagged":    result["is_flagged"],
        "fraud_reasons": result["reasons"],
        "balance":       result["balance"],
        "risk_score":    result["risk_score"],
        "risk_level":    result["risk_level"],
        "receiver_tag":  result["receiver_tag"],
    }), 201


# ── POST /api/simulate/burst ──────────────────────────────────────────────────
@txn_bp.route("/api/simulate/burst", methods=["POST"])
def simulate_burst():
    """Generate 5 rapid transactions to stress-test fraud detection."""
    data           = request.get_json(silent=True) or {}
    account_number = data.get("account_number", "").strip()
    count          = min(int(data.get("count", 5)), 10)

    user = db["users"].find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "Account not registered."}), 404

    if user.get("is_frozen", False):
        return jsonify({"error": "Account is frozen — burst blocked."}), 403

    results = []
    for _ in range(count):
        rname, racct = random.choice(RECEIVER_POOL)
        amount       = round(random.uniform(500, 75000), 2)
        ptype        = random.choice(["UPI", "NET_BANKING", "CARD", "IMPS"])
        status       = random.choices(
            ["SUCCESS", "PENDING", "FAILED"],
            weights=[65, 20, 15]
        )[0]
        # Re-fetch user to get updated balance
        user = db["users"].find_one({"account_number": account_number}) or user
        result = _process_transaction(
            sender_account   = account_number,
            receiver_name    = rname,
            receiver_account = racct,
            amount           = amount,
            payment_type     = ptype,
            status           = status,
            description      = "Burst simulation",
            user             = user,
        )
        results.append({
            "transaction":  result["tx"],
            "is_flagged":   result["is_flagged"],
            "balance":      result["balance"],
            "risk_score":   result["risk_score"],
            "risk_level":   result["risk_level"],
            "receiver_tag": result["receiver_tag"],
        })

    return jsonify({
        "message": f"{count} transactions simulated (burst mode).",
        "results": results,
    }), 201


# ── GET /api/notifications/<account_number> ───────────────────────────────────
@txn_bp.route("/api/notifications/<account_number>", methods=["GET"])
def get_notifications(account_number):
    user = db["users"].find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "User not found."}), 404

    per_page = int(request.args.get("per_page", 50))
    cursor   = (
        db["notifications"]
          .find({"account_number": account_number})
          .sort("timestamp", -1)
          .limit(per_page)
    )

    def _ser(n):
        n = dict(n)
        n.pop("_id", None)
        if hasattr(n.get("timestamp"), "isoformat"):
            n["timestamp"] = n["timestamp"].isoformat()
        return n

    notifs = [_ser(n) for n in cursor]
    return jsonify({"notifications": notifs, "total": len(notifs)}), 200


# ── POST /api/pay/qr  — PIN-authenticated QR/mobile payment ──────────────────
@txn_bp.route("/api/pay/qr", methods=["POST"])
def qr_pay():
    """
    Process a QR/mobile-based payment with 4-digit PIN verification.
    Body: {
        sender_account, receiver_name, receiver_mobile,
        receiver_upi (optional), amount, pin
    }
    """
    from datetime import datetime, timezone as tz

    MAX_ATTEMPTS  = 3
    LOCKOUT_SECS  = 300  # 5-minute lockout after 3 wrong PINs

    data           = request.get_json(silent=True) or {}
    sender_account = data.get("sender_account", "").strip()
    pin_entered    = str(data.get("pin", "")).strip()
    amount_raw     = data.get("amount")
    receiver_name  = data.get("receiver_name", "").strip()
    receiver_mobile= data.get("receiver_mobile", "").strip()
    receiver_upi   = data.get("receiver_upi", "").strip()

    # ── Basic validation ──────────────────────────────────────────────────────
    if not sender_account:
        return jsonify({"error": "sender_account required."}), 400
    if not pin_entered or not pin_entered.isdigit() or len(pin_entered) != 4:
        return jsonify({"error": "A valid 4-digit PIN is required."}), 400
    if not receiver_name:
        return jsonify({"error": "receiver_name required."}), 400
    if not receiver_mobile and not receiver_upi:
        return jsonify({"error": "receiver_mobile or receiver_upi required."}), 400

    try:
        amount = float(amount_raw)
        if amount <= 0:
            raise ValueError()
    except (ValueError, TypeError):
        return jsonify({"error": "Amount must be a positive number."}), 400

    user_col = db["users"]
    user     = user_col.find_one({"account_number": sender_account})
    if not user:
        return jsonify({"error": "Sender account not registered.", "monitored": False}), 404

    # ── Account frozen? ───────────────────────────────────────────────────────
    if user.get("is_frozen", False):
        return jsonify({"error": "Account is frozen. All transactions are blocked.", "is_frozen": True}), 403

    # ── PIN lockout check ─────────────────────────────────────────────────────
    locked_until = user.get("pin_locked_until")
    now_utc      = datetime.now(tz.utc)

    if locked_until:
        # Handle both datetime objects and ISO strings (shim vs MongoDB)
        if isinstance(locked_until, str):
            from datetime import datetime as _dt
            try:
                locked_until = _dt.fromisoformat(locked_until)
            except Exception:
                locked_until = None

        if locked_until and locked_until.tzinfo is None:
            import pytz
            locked_until = locked_until.replace(tzinfo=tz.utc)

        if locked_until and now_utc < locked_until:
            remaining = int((locked_until - now_utc).total_seconds())
            return jsonify({
                "error":   f"PIN locked. Try again in {remaining} seconds.",
                "locked":  True,
                "retry_after": remaining,
            }), 429

    # ── PIN verification ──────────────────────────────────────────────────────
    import hashlib
    stored_pin = user.get("payment_pin", "1234")
    pin_hash = hashlib.sha256(pin_entered.encode()).hexdigest()
    if pin_entered != stored_pin and pin_hash != stored_pin:
        failed = user.get("pin_failed_attempts", 0) + 1
        update = {"$set": {"pin_failed_attempts": failed}}

        if failed >= MAX_ATTEMPTS:
            from datetime import timedelta
            lock_time = now_utc + timedelta(seconds=LOCKOUT_SECS)
            update["$set"]["pin_locked_until"] = lock_time
            user_col.update_one({"account_number": sender_account}, update)
            return jsonify({
                "error":   "Too many wrong PINs. Account payment blocked for 5 minutes.",
                "locked":  True,
                "retry_after": LOCKOUT_SECS,
            }), 429

        user_col.update_one({"account_number": sender_account}, update)
        remaining_attempts = MAX_ATTEMPTS - failed
        return jsonify({
            "error":              f"Incorrect PIN. {remaining_attempts} attempt(s) remaining.",
            "incorrect_pin":      True,
            "attempts_remaining": remaining_attempts,
        }), 401

    # ── PIN correct — reset counter ───────────────────────────────────────────
    user_col.update_one(
        {"account_number": sender_account},
        {"$set": {"pin_failed_attempts": 0, "pin_locked_until": None}}
    )

    # ── Determine receiver UPI/account string ─────────────────────────────────
    receiver_account = receiver_upi if receiver_upi else f"{receiver_mobile}@upi"

    # ── Insufficient balance check ────────────────────────────────────────────
    if user.get("balance", 0.0) < amount:
        return jsonify({"error": "Insufficient balance.", "insufficient": True}), 402

    # ── Process payment ───────────────────────────────────────────────────────
    result = _process_transaction(
        sender_account   = sender_account,
        receiver_name    = receiver_name,
        receiver_account = receiver_account,
        amount           = amount,
        payment_type     = "UPI",
        status           = "SUCCESS",
        description      = f"QR Pay to {receiver_name}",
        channel          = "Mobile App",
        user             = user_col.find_one({"account_number": sender_account}),
    )

    return jsonify({
        "message":       "Payment successful.",
        "transaction":   result["tx"],
        "is_flagged":    result["is_flagged"],
        "fraud_reasons": result["reasons"],
        "balance":       result["balance"],
        "risk_score":    result["risk_score"],
        "risk_level":    result["risk_level"],
        "receiver_tag":  result["receiver_tag"],
        "receiver_name": receiver_name,
        "receiver_upi":  receiver_account,
        "amount":        amount,
    }), 201

