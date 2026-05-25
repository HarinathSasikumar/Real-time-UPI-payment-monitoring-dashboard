"""
Payment Routes — Three core payment APIs
POST /api/pay/mobile        — Send money to a mobile number
POST /api/pay/bills         — Pay a utility/recharge bill
POST /api/pay/bank-transfer — Transfer to a bank account (IFSC)

All three share:
  • 4-digit PIN verification (3-attempt lockout)
  • Account-frozen guard
  • Balance check
  • Fraud risk score + receiver tag
  • 10-second UNDO window (transaction starts as PENDING)
  • SMS notification
  • WebSocket broadcast
"""
from flask import Blueprint, request, jsonify
from datetime import datetime, timezone as tz, timedelta

from models.transaction import create_transaction, transaction_to_dict
from services.fraud_detection import FraudDetector
from services.notification import send_sms

payment_bp = Blueprint("payment_bp", __name__)

db       = None
socketio = None

# ── IFSC → Bank name lookup (simulated subset) ───────────────────────────────
IFSC_BANK_MAP = {
    "SBIN": "State Bank of India",
    "HDFC": "HDFC Bank",
    "ICIC": "ICICI Bank",
    "UTIB": "Axis Bank",
    "KKBK": "Kotak Mahindra Bank",
    "PUNB": "Punjab National Bank",
    "BARB": "Bank of Baroda",
    "UBIN": "Union Bank of India",
    "CNRB": "Canara Bank",
    "IOBA": "Indian Overseas Bank",
    "IDBI": "IDBI Bank",
    "YESB": "Yes Bank",
    "INDB": "IndusInd Bank",
    "FDRL": "Federal Bank",
    "KARB": "Karnataka Bank",
}

BILL_BILLER_MAP = {
    "electricity": "BESCOM / State Electricity Board",
    "water":       "Municipal Water Works",
    "gas":         "Indane / HP / Bharat Gas",
    "broadband":   "ACT Fibernet / BSNL Broadband",
    "dth":         "Tata Play / DD Dish",
    "recharge":    "Jio / Airtel / Vi Prepaid",
    "insurance":   "LIC / HDFC Life Insurance",
    "emi":         "HDFC / ICICI Loan EMI",
    "rent":        "Society / Landlord Portal",
    "credit_card": "Credit Card Bill Payment",
}


def init_payment_routes(database, sio):
    global db, socketio
    db       = database
    socketio = sio


# ─────────────────────────────────────────────────────────────────────────────
# Shared PIN verification helper
# ─────────────────────────────────────────────────────────────────────────────
def _verify_pin(user: dict, pin_entered: str, user_col, sender_account: str):
    """
    Returns (ok: bool, error_response: dict | None, http_code: int | None)
    Sets ok=True if PIN is correct; otherwise returns JSON-ready error dict.
    """
    MAX_ATTEMPTS  = 3
    LOCKOUT_SECS  = 300
    now_utc       = datetime.now(tz.utc)

    locked_until = user.get("pin_locked_until")
    if locked_until:
        if isinstance(locked_until, str):
            try:
                locked_until = datetime.fromisoformat(locked_until)
            except Exception:
                locked_until = None
        if locked_until and locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=tz.utc)
        if locked_until and now_utc < locked_until:
            remaining = int((locked_until - now_utc).total_seconds())
            return False, {
                "error":       f"PIN locked. Try again in {remaining} seconds.",
                "locked":      True,
                "retry_after": remaining,
            }, 429

    import hashlib
    stored_pin = user.get("payment_pin", "1234")
    pin_hash = hashlib.sha256(pin_entered.encode()).hexdigest()
    if pin_entered != stored_pin and pin_hash != stored_pin:
        failed = user.get("pin_failed_attempts", 0) + 1
        update = {"$set": {"pin_failed_attempts": failed}}
        if failed >= MAX_ATTEMPTS:
            lock_time = now_utc + timedelta(seconds=LOCKOUT_SECS)
            update["$set"]["pin_locked_until"] = lock_time
            user_col.update_one({"account_number": sender_account}, update)
            return False, {
                "error":       "Too many wrong PINs. Payment blocked for 5 minutes.",
                "locked":      True,
                "retry_after": LOCKOUT_SECS,
            }, 429
        user_col.update_one({"account_number": sender_account}, update)
        remaining_attempts = MAX_ATTEMPTS - failed
        return False, {
            "error":              f"Incorrect PIN. {remaining_attempts} attempt(s) remaining.",
            "incorrect_pin":      True,
            "attempts_remaining": remaining_attempts,
        }, 401

    # Correct — reset counter
    user_col.update_one(
        {"account_number": sender_account},
        {"$set": {"pin_failed_attempts": 0, "pin_locked_until": None}}
    )
    return True, None, None


# ─────────────────────────────────────────────────────────────────────────────
# Shared transaction processor
# ─────────────────────────────────────────────────────────────────────────────
def _process_payment(
    sender_account, receiver_name, receiver_account,
    amount, payment_type, description, user,
    category="transfer", channel="Mobile App",
):
    """
    Create PENDING transaction → fraud check → deduct balance → persist → SMS → WS.
    Returns serialised tx dict  + fraud metadata.
    """
    user_col = db["users"]
    txn_col  = db["transactions"]

    # Deduct balance immediately (transaction is 'PENDING' but money is reserved)
    current_balance = user.get("balance", 0.0)
    balance_after   = round(max(0.0, current_balance - amount), 2)
    user_col.update_one(
        {"account_number": sender_account},
        {"$set": {"balance": balance_after}}
    )

    tx_doc = create_transaction(
        sender_account   = sender_account,
        receiver_name    = receiver_name,
        receiver_account = receiver_account,
        amount           = amount,
        payment_type     = payment_type,
        status           = "PENDING",       # starts PENDING — undo window
        description      = description,
        channel          = channel,
        balance_after    = balance_after,
        category         = category,
        undo_window_secs = 10,
    )

    # Fraud detection (also sets risk_score, risk_level, receiver_tag on tx_doc)
    detector            = FraudDetector(db)
    is_flagged, reasons = detector.analyze(tx_doc, user)
    tx_doc["is_flagged"]    = is_flagged
    tx_doc["fraud_reasons"] = reasons

    # Persist
    res = txn_col.insert_one(tx_doc)
    tx_doc["_id"] = str(res.inserted_id)

    # Update known receivers
    user_col.update_one(
        {"account_number": sender_account},
        {"$addToSet": {"known_receivers": receiver_account}}
    )

    # SMS alert (PENDING state)
    send_sms(
        phone_number  = user.get("phone_number", ""),
        transaction   = tx_doc,
        user_name     = user.get("name", "Account Holder"),
        is_fraudulent = is_flagged,
    )

    tx_serial = transaction_to_dict(tx_doc)

    # Compute seconds remaining in undo window
    undo_exp = tx_doc.get("undo_expires_at")
    if isinstance(undo_exp, datetime):
        secs_left = max(0, int((undo_exp - datetime.now(tz.utc)).total_seconds()))
    else:
        secs_left = 10

    # WebSocket broadcast
    socketio.emit("new_transaction", {
        "transaction":    tx_serial,
        "account_number": sender_account,
        "is_flagged":     is_flagged,
        "fraud_reasons":  reasons,
        "balance":        balance_after,
        "risk_score":     tx_doc.get("risk_score", 0),
        "risk_level":     tx_doc.get("risk_level", "low"),
        "receiver_tag":   tx_doc.get("receiver_tag", "unknown"),
    })
    socketio.emit("balance_update", {
        "account_number": sender_account,
        "balance":        balance_after,
        "timestamp":      datetime.now(tz.utc).isoformat(),
    })

    # Schedule auto-finalization after 10 seconds
    _schedule_finalize(tx_doc["transaction_id"], sender_account, secs_left)

    return {
        "tx":          tx_serial,
        "is_flagged":  is_flagged,
        "reasons":     reasons,
        "balance":     balance_after,
        "undo_window": secs_left,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Auto-finalizer — background thread per pending transaction
# ─────────────────────────────────────────────────────────────────────────────
import threading

def _schedule_finalize(tx_id: str, sender_account: str, delay: int):
    """After `delay` seconds, move PENDING → SUCCESS (if not already CANCELLED)."""
    def _finalize():
        import time
        time.sleep(delay)
        if db is None:
            return
        txn_col  = db["transactions"]
        result   = txn_col.find_one({"transaction_id": tx_id})
        if result and result.get("status") == "PENDING":
            txn_col.update_one(
                {"transaction_id": tx_id},
                {"$set": {"status": "SUCCESS"}}
            )
            tx_serial = transaction_to_dict({**result, "status": "SUCCESS"})
            socketio.emit("transaction_finalized", {
                "transaction_id": tx_id,
                "status":         "SUCCESS",
                "account_number": sender_account,
                "transaction":    tx_serial,
            })

    t = threading.Thread(target=_finalize, daemon=True)
    t.start()


# ─────────────────────────────────────────────────────────────────────────────
# POST /api/pay/mobile
# ─────────────────────────────────────────────────────────────────────────────
@payment_bp.route("/api/pay/mobile", methods=["POST"])
def pay_mobile():
    """
    Send money to mobile number.
    Body: { sender_account, receiver_mobile, amount, pin, receiver_name? }
    """
    data           = request.get_json(silent=True) or {}
    sender_account = str(data.get("sender_account", "")).strip()
    receiver_mobile= str(data.get("receiver_mobile", "")).strip()
    amount_raw     = data.get("amount")
    pin_entered    = str(data.get("pin", "")).strip()
    receiver_name  = str(data.get("receiver_name", "")).strip()

    # ── Validation ────────────────────────────────────────────────────────────
    if not sender_account:
        return jsonify({"error": "sender_account is required."}), 400
    if not receiver_mobile or not receiver_mobile.isdigit() or len(receiver_mobile) not in (10, 12):
        return jsonify({"error": "A valid 10-digit mobile number is required."}), 400
    if not pin_entered or not pin_entered.isdigit() or len(pin_entered) != 4:
        return jsonify({"error": "A valid 4-digit PIN is required."}), 400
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
    if user.get("is_frozen", False):
        return jsonify({"error": "Account is frozen. All transactions are blocked.", "is_frozen": True}), 403

    # ── PIN verification ──────────────────────────────────────────────────────
    ok, err_body, err_code = _verify_pin(user, pin_entered, user_col, sender_account)
    if not ok:
        return jsonify(err_body), err_code

    # ── Balance check ─────────────────────────────────────────────────────────
    if user.get("balance", 0.0) < amount:
        return jsonify({"error": "Insufficient balance.", "insufficient": True}), 402

    # ── Auto-fetch or generate receiver name ──────────────────────────────────
    if not receiver_name:
        match = user_col.find_one({"phone_number": receiver_mobile})
        if match:
            receiver_name = match["name"]
        else:
            last4 = receiver_mobile[-4:]
            receiver_name = f"User {last4}"

    receiver_account = f"{receiver_mobile}@upi"

    # ── Process ───────────────────────────────────────────────────────────────
    # Re-fetch user for latest balance
    user = user_col.find_one({"account_number": sender_account})
    result = _process_payment(
        sender_account   = sender_account,
        receiver_name    = receiver_name,
        receiver_account = receiver_account,
        amount           = amount,
        payment_type     = "UPI",
        description      = f"Mobile Pay to {receiver_name} ({receiver_mobile})",
        user             = user,
        category         = "mobile_transfer",
        channel          = "Mobile App",
    )

    return jsonify({
        "message":        "Payment initiated. You have 10 seconds to undo.",
        "transaction":    result["tx"],
        "receiver_name":  receiver_name,
        "receiver_mobile": receiver_mobile,
        "receiver_upi":   receiver_account,
        "amount":         amount,
        "balance":        result["balance"],
        "is_flagged":     result["is_flagged"],
        "fraud_reasons":  result["reasons"],
        "risk_score":     result["tx"].get("risk_score", 0),
        "risk_level":     result["tx"].get("risk_level", "low"),
        "receiver_tag":   result["tx"].get("receiver_tag", "unknown"),
        "undo_window_sec":result["undo_window"],
        "transaction_id": result["tx"]["transaction_id"],
    }), 201


# ─────────────────────────────────────────────────────────────────────────────
# POST /api/pay/bills
# ─────────────────────────────────────────────────────────────────────────────
@payment_bp.route("/api/pay/bills", methods=["POST"])
def pay_bills():
    """
    Pay a utility bill.
    Body: { sender_account, bill_type, consumer_number, amount, pin }
    bill_type: electricity | water | gas | broadband | dth | recharge |
               insurance | emi | rent | credit_card
    """
    data            = request.get_json(silent=True) or {}
    sender_account  = str(data.get("sender_account", "")).strip()
    bill_type       = str(data.get("bill_type", "")).strip().lower()
    consumer_number = str(data.get("consumer_number", "")).strip()
    amount_raw      = data.get("amount")
    pin_entered     = str(data.get("pin", "")).strip()

    # ── Validation ────────────────────────────────────────────────────────────
    if not sender_account:
        return jsonify({"error": "sender_account is required."}), 400
    if not bill_type:
        return jsonify({"error": "bill_type is required."}), 400
    if not consumer_number:
        return jsonify({"error": "consumer_number is required."}), 400
    if not pin_entered or not pin_entered.isdigit() or len(pin_entered) != 4:
        return jsonify({"error": "A valid 4-digit PIN is required."}), 400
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
    if user.get("is_frozen", False):
        return jsonify({"error": "Account is frozen. All transactions are blocked.", "is_frozen": True}), 403

    # ── PIN verification ──────────────────────────────────────────────────────
    ok, err_body, err_code = _verify_pin(user, pin_entered, user_col, sender_account)
    if not ok:
        return jsonify(err_body), err_code

    # ── Balance check ─────────────────────────────────────────────────────────
    if user.get("balance", 0.0) < amount:
        return jsonify({"error": "Insufficient balance.", "insufficient": True}), 402

    # ── Simulate bill validation ──────────────────────────────────────────────
    biller_name     = BILL_BILLER_MAP.get(bill_type, f"{bill_type.title()} Biller")
    display_con     = consumer_number[-4:] if len(consumer_number) >= 4 else consumer_number
    receiver_name   = f"{biller_name} – {display_con}"
    receiver_account= f"BILL_{bill_type.upper()}_{consumer_number}"

    # ── Process ───────────────────────────────────────────────────────────────
    user = user_col.find_one({"account_number": sender_account})
    result = _process_payment(
        sender_account   = sender_account,
        receiver_name    = receiver_name,
        receiver_account = receiver_account,
        amount           = amount,
        payment_type     = "BILL_PAYMENT",
        description      = f"{bill_type.title()} bill for consumer {consumer_number}",
        user             = user,
        category         = "bills",
        channel          = "Mobile App",
    )

    return jsonify({
        "message":         "Bill payment initiated. You have 10 seconds to undo.",
        "transaction":     result["tx"],
        "bill_type":       bill_type,
        "biller_name":     biller_name,
        "consumer_number": consumer_number,
        "amount":          amount,
        "balance":         result["balance"],
        "is_flagged":      result["is_flagged"],
        "fraud_reasons":   result["reasons"],
        "risk_score":      result["tx"].get("risk_score", 0),
        "risk_level":      result["tx"].get("risk_level", "low"),
        "receiver_tag":    result["tx"].get("receiver_tag", "unknown"),
        "undo_window_sec": result["undo_window"],
        "transaction_id":  result["tx"]["transaction_id"],
    }), 201


# ─────────────────────────────────────────────────────────────────────────────
# POST /api/pay/bank-transfer
# ─────────────────────────────────────────────────────────────────────────────
@payment_bp.route("/api/pay/bank-transfer", methods=["POST"])
def bank_transfer():
    """
    Transfer money to a bank account number + IFSC code.
    Body: { sender_account, receiver_account, ifsc_code, amount, pin, receiver_name? }
    """
    data             = request.get_json(silent=True) or {}
    sender_account   = str(data.get("sender_account", "")).strip()
    receiver_account = str(data.get("receiver_account", "")).strip()
    ifsc_code        = str(data.get("ifsc_code", "")).strip().upper()
    amount_raw       = data.get("amount")
    pin_entered      = str(data.get("pin", "")).strip()
    receiver_name    = str(data.get("receiver_name", "")).strip()

    # ── Validation ────────────────────────────────────────────────────────────
    if not sender_account:
        return jsonify({"error": "sender_account is required."}), 400
    if not receiver_account:
        return jsonify({"error": "receiver_account is required."}), 400
    if not ifsc_code or len(ifsc_code) != 11:
        return jsonify({"error": "IFSC code must be exactly 11 characters (e.g. SBIN0001234)."}), 400
    if not pin_entered or not pin_entered.isdigit() or len(pin_entered) != 4:
        return jsonify({"error": "A valid 4-digit PIN is required."}), 400
    try:
        amount = float(amount_raw)
        if amount <= 0:
            raise ValueError()
    except (ValueError, TypeError):
        return jsonify({"error": "Amount must be a positive number."}), 400

    # ── IFSC lookup (simulated) ───────────────────────────────────────────────
    bank_prefix  = ifsc_code[:4]
    bank_name    = IFSC_BANK_MAP.get(bank_prefix, "Unknown Bank")
    branch_code  = ifsc_code[5:]   # chars 5-10 are branch code (char 4 is always 0)
    is_valid_ifsc = bank_prefix.isalpha() and ifsc_code[4] == "0" and branch_code.isdigit()
    if not is_valid_ifsc:
        return jsonify({
            "error":    f"Invalid IFSC format. Expected: AAAA0NNNNNN (e.g. SBIN0001234). Got: {ifsc_code}",
            "ifsc_tip": "4 letters + 0 + 6 digits"
        }), 400

    user_col = db["users"]
    user     = user_col.find_one({"account_number": sender_account})
    if not user:
        return jsonify({"error": "Sender account not registered.", "monitored": False}), 404
    if user.get("is_frozen", False):
        return jsonify({"error": "Account is frozen. All transactions are blocked.", "is_frozen": True}), 403

    # ── PIN verification ──────────────────────────────────────────────────────
    ok, err_body, err_code = _verify_pin(user, pin_entered, user_col, sender_account)
    if not ok:
        return jsonify(err_body), err_code

    # ── Balance check ─────────────────────────────────────────────────────────
    if user.get("balance", 0.0) < amount:
        return jsonify({"error": "Insufficient balance.", "insufficient": True}), 402

    # ── Auto-generate receiver name if not provided ───────────────────────────
    if not receiver_name:
        last4 = receiver_account[-4:] if len(receiver_account) >= 4 else receiver_account
        receiver_name = f"{bank_name} A/C …{last4}"

    # ── Process ───────────────────────────────────────────────────────────────
    user = user_col.find_one({"account_number": sender_account})
    result = _process_payment(
        sender_account   = sender_account,
        receiver_name    = receiver_name,
        receiver_account = receiver_account,
        amount           = amount,
        payment_type     = "BANK_TRANSFER",
        description      = f"Bank Transfer via {ifsc_code} ({bank_name})",
        user             = user,
        category         = "bank_transfer",
        channel          = "Net Banking",
    )

    return jsonify({
        "message":         "Bank transfer initiated. You have 10 seconds to undo.",
        "transaction":     result["tx"],
        "receiver_name":   receiver_name,
        "receiver_account":receiver_account,
        "ifsc_code":       ifsc_code,
        "bank_name":       bank_name,
        "amount":          amount,
        "balance":         result["balance"],
        "is_flagged":      result["is_flagged"],
        "fraud_reasons":   result["reasons"],
        "risk_score":      result["tx"].get("risk_score", 0),
        "risk_level":      result["tx"].get("risk_level", "low"),
        "receiver_tag":    result["tx"].get("receiver_tag", "unknown"),
        "undo_window_sec": result["undo_window"],
        "transaction_id":  result["tx"]["transaction_id"],
    }), 201
