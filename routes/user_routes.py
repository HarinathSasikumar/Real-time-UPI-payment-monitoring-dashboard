"""
User Routes — Enhanced
POST  /api/register                      — register a new user account
GET   /api/user/<acct>                   — fetch user profile (includes balance)
POST  /api/freeze                        — toggle freeze on/off
GET   /api/stats/<acct>                  — transaction summary stats
PATCH /api/user/<acct>/settings          — update per-account fraud thresholds
POST  /api/user/<acct>/change-pin        — securely change the UPI/payment PIN
"""
from flask import Blueprint, request, jsonify
from models.user import create_user, user_to_dict, mask_account, mask_mobile
from datetime import datetime, timezone, timedelta
from services.bank_api import fetch_real_balance
import hashlib

user_bp = Blueprint("user_bp", __name__)

db = None


def init_routes(database):
    global db
    db = database


# ── Register ──────────────────────────────────────────────────────────────────
@user_bp.route("/api/register", methods=["POST"])
def register():
    data     = request.get_json(silent=True) or {}
    required = ["account_number", "upi_id", "phone_number", "name"]
    missing  = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

    col      = db["users"]
    existing = col.find_one({"account_number": data["account_number"].strip()})
    if existing:
        return jsonify({"error": "Account already registered."}), 409

    # ────── AUTOMATED BANK CONNECTION ──────
    # Instead of asking the user for their balance, we "connect" to their bank
    # and fetch the authoritative real balance based on their account/UPI.
    try:
        real_balance = fetch_real_balance(
            account_number=data["account_number"].strip(),
            upi_id=data["upi_id"].strip()
        )
    except Exception as e:
        return jsonify({"error": "Failed to securely connect to bank API."}), 502

    user_doc = create_user(
        account_number = data["account_number"],
        upi_id         = data["upi_id"],
        phone_number   = data["phone_number"],
        name           = data["name"],
        email          = data.get("email", ""),
        balance        = real_balance,
    )
    # Auto-monitor ON by default so transactions are detected immediately
    user_doc["auto_monitor"] = True
    result = col.insert_one(user_doc)
    user_doc["_id"] = str(result.inserted_id)

    # Return the fetched balance so the frontend can display it in the success message
    return jsonify({
        "message": "We securely connected to your bank.",
        "user": {
            "account_number": user_doc["account_number"],
            "name": user_doc["name"],
            "balance": user_doc["balance"]
        }
    }), 201


# ── Get user ──────────────────────────────────────────────────────────────────
@user_bp.route("/api/user/<account_number>", methods=["GET"])
def get_user(account_number):
    col  = db["users"]
    user = col.find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "User not found."}), 404
    d = user_to_dict(user)
    d["masked_account"] = mask_account(account_number)
    d["auto_monitor"]   = user.get("auto_monitor", False)
    return jsonify(d), 200


# ── Freeze / Unfreeze ─────────────────────────────────────────────────────────
@user_bp.route("/api/freeze", methods=["POST"])
def freeze_account():
    data           = request.get_json(silent=True) or {}
    account_number = data.get("account_number", "").strip()
    freeze_state   = data.get("freeze", True)

    if not account_number:
        return jsonify({"error": "account_number required."}), 400

    col  = db["users"]
    user = col.find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "User not found."}), 404

    col.update_one(
        {"account_number": account_number},
        {"$set": {"is_frozen": bool(freeze_state)}}
    )

    action  = "frozen" if freeze_state else "unfrozen"
    message = f"Account {mask_account(account_number)} has been {action}."
    print(f"[ADMIN ALERT] {message}")

    return jsonify({"message": message, "is_frozen": bool(freeze_state)}), 200


# ── Stats ─────────────────────────────────────────────────────────────────────
@user_bp.route("/api/stats/<account_number>", methods=["GET"])
def get_stats(account_number):
    col  = db["users"]
    user = col.find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "User not found."}), 404

    txn_col  = db["transactions"]
    pipeline = [
        {"$match":  {"sender_account": account_number}},
        {"$group":  {
            "_id":          "$status",
            "count":        {"$sum": 1},
            "total_amount": {"$sum": "$amount"},
        }},
    ]
    status_agg  = list(txn_col.aggregate(pipeline))

    stats       = {"SUCCESS": {"count": 0, "total": 0},
                   "FAILED":  {"count": 0, "total": 0},
                   "PENDING": {"count": 0, "total": 0}}
    total_count = 0
    total_amt   = 0.0
    flagged_cnt = txn_col.count_documents(
        {"sender_account": account_number, "is_flagged": True}
    )

    for s in status_agg:
        key = s["_id"]
        if key in stats:
            stats[key]["count"] = s["count"]
            stats[key]["total"] = s["total_amount"]
        total_count += s["count"]
        total_amt   += s["total_amount"]

    # Payment-type breakdown for analytics
    ptype_pipeline = [
        {"$match": {"sender_account": account_number}},
        {"$group": {
            "_id":   "$payment_type",
            "count": {"$sum": 1},
            "total": {"$sum": "$amount"},
        }},
    ]
    ptype_agg = list(txn_col.aggregate(ptype_pipeline))

    return jsonify({
        "account_number":       account_number,
        "total_transactions":   total_count,
        "total_amount":         total_amt,
        "flagged_transactions": flagged_cnt,
        "is_frozen":            user.get("is_frozen", False),
        "balance":              user.get("balance", 0.0),
        "status_breakdown":     stats,
        "payment_type_breakdown": ptype_agg,
    }), 200


# ── Per-account security settings ─────────────────────────────────────────────
@user_bp.route("/api/user/<account_number>/settings", methods=["PATCH"])
def update_settings(account_number):
    data = request.get_json(silent=True) or {}
    col  = db["users"]
    user = col.find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "User not found."}), 404

    allowed_keys = ["high_amount", "rapid_tx_window", "rapid_tx_limit", "unknown_receiver"]
    overrides    = {}
    for k in allowed_keys:
        if k in data:
            try:
                overrides[k] = float(data[k]) if data[k] not in (None, "") else None
            except (ValueError, TypeError):
                pass

    if overrides:
        updates = {f"fraud_threshold_override.{k}": v for k, v in overrides.items()}
        col.update_one({"account_number": account_number}, {"$set": updates})

    updated = col.find_one({"account_number": account_number})
    return jsonify({
        "message":  "Settings updated.",
        "settings": updated.get("fraud_threshold_override", {}),
    }), 200


# ── Sync real account balance ──────────────────────────────────────────────────
@user_bp.route("/api/user/<account_number>/balance", methods=["PATCH"])
def update_balance(account_number):
    """
    Allow the user to sync their real bank balance at any time.
    The new balance is saved and a balance_update WebSocket event is broadcast.
    Body: { "balance": 85000.00 }
    """
    data = request.get_json(silent=True) or {}
    col  = db["users"]
    user = col.find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "User not found."}), 404

    balance_raw = data.get("balance")
    if balance_raw is None or balance_raw == "":
        return jsonify({"error": "Balance value is required."}), 400
    try:
        new_balance = float(balance_raw)
        if new_balance < 0:
            return jsonify({"error": "Balance cannot be negative."}), 400
    except (ValueError, TypeError):
        return jsonify({"error": "Balance must be a valid number."}), 400

    col.update_one(
        {"account_number": account_number},
        {"$set": {"balance": new_balance}}
    )

    # Broadcast real-time balance update via WebSocket
    from app import socketio as _sio
    from datetime import datetime, timezone
    try:
        _sio.emit("balance_update", {
            "account_number": account_number,
            "balance":        new_balance,
            "timestamp":      datetime.now(timezone.utc).isoformat(),
        })
    except Exception:
        pass  # WebSocket emit is best-effort

    return jsonify({
        "message": f"Balance updated to ₹{new_balance:,.2f}.",
        "balance": new_balance,
    }), 200


# ── GET /balance ────────────────────────────────────────────────────────
@user_bp.route("/api/balance/<account_number>", methods=["GET"])
def get_balance(account_number):
    """
    Fetch the current balance for an account.
    """
    col  = db["users"]
    user = col.find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "User not found."}), 404

    return jsonify({
        "account_number": account_number,
        "balance": user.get("balance", 0.0),
        "is_verified_balance": user.get("is_verified_balance", False),
        "last_sync_source": user.get("last_sync_source", "local_calc")
    }), 200


# ── Contacts (known receivers for QR Pay auto-name) ────────────────────────
@user_bp.route("/api/contacts/<account_number>", methods=["GET"])
def get_contacts(account_number):
    """
    Return a list of known receivers for this account.
    Also supports lookup by mobile number for auto-name generation.
    Query param: ?mobile=9876543210 → returns name for that mobile if known.
    """
    col  = db["users"]
    user = col.find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "User not found."}), 404

    mobile_query = request.args.get("mobile", "").strip()

    if mobile_query:
        # Look up if any registered user has this phone number
        match = col.find_one({"phone_number": mobile_query})
        if match:
            return jsonify({
                "found":  True,
                "name":   match["name"],
                "mobile": mask_mobile(mobile_query),
                "upi_id": match.get("upi_id", ""),
            }), 200
        else:
            # Generate auto-name from last 4 digits
            last4 = mobile_query[-4:] if len(mobile_query) >= 4 else mobile_query
            return jsonify({
                "found":  False,
                "name":   f"User {last4}",
                "mobile": mask_mobile(mobile_query),
                "upi_id": "",
            }), 200

    # Return full known-receivers list
    known = user.get("known_receivers", [])
    return jsonify({
        "account_number": account_number,
        "known_receivers": known,
    }), 200


# ── Set / Change payment PIN ───────────────────────────────────────────────
@user_bp.route("/api/user/<account_number>/set-pin", methods=["POST"])
def set_pin(account_number):
    """
    Set or change the 4-digit payment PIN.
    Body: { "pin": "4321" }
    For existing accounts that don't have a PIN yet, this also works.
    """
    data = request.get_json(silent=True) or {}
    col  = db["users"]
    user = col.find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "User not found."}), 404

    new_pin = str(data.get("pin", "")).strip()
    if not new_pin.isdigit() or len(new_pin) != 4:
        return jsonify({"error": "PIN must be exactly 4 digits."}), 400

    col.update_one(
        {"account_number": account_number},
        {"$set": {
            "payment_pin":         new_pin,
            "pin_failed_attempts": 0,
            "pin_locked_until":    None,
        }}
    )
    return jsonify({"message": "PIN updated successfully."}), 200


# ── POST /api/login — Secure App Login ─────────────────────────────────────────
@user_bp.route("/api/login", methods=["POST"])
def login():
    """
    Authenticate user via account number and 4-digit login PIN.
    Includes brute-force protection (3-attempt lockout).
    """
    from datetime import datetime, timedelta, timezone as tz

    MAX_ATTEMPTS = 3
    LOCKOUT_MINS = 5

    data           = request.get_json(silent=True) or {}
    account_number = data.get("account_number", "").strip()
    pin_entered    = str(data.get("pin", "")).strip()

    if not account_number:
        return jsonify({"error": "Account number is required."}), 400
    if not pin_entered:
        return jsonify({"error": "Login PIN is required."}), 400

    col  = db["users"]
    user = col.find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "Account not registered."}), 404

    # ── 1. Check Lockout Status ──
    locked_until = user.get("login_locked_until")
    now_utc      = datetime.now(tz.utc)

    if locked_until:
        # Normalize locked_until (handle string or datetime)
        if isinstance(locked_until, str):
            try:
                locked_until = datetime.fromisoformat(locked_until)
            except:
                locked_until = None
        
        if locked_until and locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=tz.utc)

        if locked_until and now_utc < locked_until:
            remaining_secs = int((locked_until - now_utc).total_seconds())
            mins = (remaining_secs // 60) + 1
            return jsonify({
                "error":       f"Account temporarily locked due to multiple failed attempts. Try again in {mins} minute(s).",
                "locked":      True,
                "retry_after": remaining_secs
            }), 429

    # ── 2. Verify PIN ──
    stored_pin = user.get("login_pin", "1234")
    if pin_entered != stored_pin:
        failed = user.get("login_failed_attempts", 0) + 1
        update = {"$set": {"login_failed_attempts": failed}}

        if failed >= MAX_ATTEMPTS:
            lock_time = now_utc + timedelta(minutes=LOCKOUT_MINS)
            update["$set"]["login_locked_until"] = lock_time
            col.update_one({"account_number": account_number}, update)
            # Log the security event
            print(f"[SECURITY ALERT] {account_number} locked for {LOCKOUT_MINS}m after {failed} failures.")
            return jsonify({
                "error":  "Account temporarily locked due to multiple failed attempts.",
                "locked": True,
                "retry_after": LOCKOUT_MINS * 60
            }), 429
        
        col.update_one({"account_number": account_number}, update)
        remaining = MAX_ATTEMPTS - failed
        return jsonify({
            "error":              "Incorrect PIN",
            "incorrect_pin":      True,
            "attempts_remaining": remaining
        }), 401

    # ── 3. Success — Reset counters & auto-sync balance ──
    # Automatically fetch the actual real bank balance whenever the user logs in.
    try:
        from services.bank_api import fetch_real_balance
        real_balance = fetch_real_balance(account_number, user.get("upi_id", ""))
        user["balance"] = real_balance
        user["is_verified_balance"] = True
    except Exception as e:
        print(f"Failed to auto-sync real balance on login: {e}")

    col.update_one(
        {"account_number": account_number},
        {"$set": {
            "login_failed_attempts": 0, 
            "login_locked_until": None,
            "balance": user.get("balance", 0.0),
            "is_verified_balance": user.get("is_verified_balance", False)
        }}
    )
    
    # Normally we'd return a session JWT here. For simplicity in this bank demo,
    # we return a success flag and user info.
    return jsonify({
        "message": "Login successful",
        "user":    {
            "account_number": account_number, 
            "name": user["name"],
            "balance": user.get("balance", 0.0)
        }
    }), 200


# ── Change UPI / Payment PIN ──────────────────────────────────────────────────
@user_bp.route("/api/user/<account_number>/change-pin", methods=["POST"])
def change_pin(account_number):
    """
    Securely change the 4-digit UPI/payment PIN.
    Body: { "current_pin": "1234", "new_pin": "5678" }

    Security:
      - Verify current PIN (support both plain-text legacy and SHA-256 hashed)
      - Reject if new PIN == current PIN
      - 3-attempt brute-force lockout (5 min cool-down)
      - New PIN stored as SHA-256 hash
    """
    MAX_ATTEMPTS = 3
    LOCKOUT_MINS = 5

    data           = request.get_json(silent=True) or {}
    current_pin    = str(data.get("current_pin", "")).strip()
    new_pin        = str(data.get("new_pin",     "")).strip()

    # ── Basic field validation ──
    if not current_pin:
        return jsonify({"error": "Current PIN is required."}), 400
    if not new_pin:
        return jsonify({"error": "New PIN is required."}), 400
    if not new_pin.isdigit() or len(new_pin) != 4:
        return jsonify({"error": "New PIN must be exactly 4 digits."}), 400
    if not current_pin.isdigit() or len(current_pin) != 4:
        return jsonify({"error": "Current PIN must be exactly 4 digits."}), 400

    col  = db["users"]
    user = col.find_one({"account_number": account_number})
    if not user:
        return jsonify({"error": "User not found."}), 404

    now_utc = datetime.now(timezone.utc)

    # ── 1. Check PIN-change lockout ──
    locked_until = user.get("pin_change_locked_until")
    if locked_until:
        if isinstance(locked_until, str):
            try:
                locked_until = datetime.fromisoformat(locked_until)
            except Exception:
                locked_until = None
        if locked_until and locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=timezone.utc)
        if locked_until and now_utc < locked_until:
            remaining = int((locked_until - now_utc).total_seconds())
            mins = (remaining // 60) + 1
            return jsonify({
                "error":       f"PIN change blocked for {mins} more minute(s) due to too many failed attempts.",
                "locked":      True,
                "retry_after": remaining,
            }), 429

    # ── 2. Verify current PIN (plain-text legacy OR SHA-256 hash) ──
    stored_payment_pin = user.get("payment_pin", "1234")
    current_pin_hash   = hashlib.sha256(current_pin.encode()).hexdigest()

    pin_correct = (
        current_pin == stored_payment_pin                  # plain-text (legacy)
        or current_pin_hash == stored_payment_pin          # hashed match
    )

    if not pin_correct:
        failed = user.get("pin_change_failed_attempts", 0) + 1
        update = {"$set": {"pin_change_failed_attempts": failed}}

        if failed >= MAX_ATTEMPTS:
            lock_time = now_utc + timedelta(minutes=LOCKOUT_MINS)
            update["$set"]["pin_change_locked_until"] = lock_time.isoformat()
            col.update_one({"account_number": account_number}, update)
            print(f"[SECURITY] {account_number}: PIN-change locked for {LOCKOUT_MINS}m after {failed} failures.")
            return jsonify({
                "error":  f"Too many incorrect attempts. PIN change blocked for {LOCKOUT_MINS} minutes.",
                "locked": True,
                "retry_after": LOCKOUT_MINS * 60,
            }), 429

        col.update_one({"account_number": account_number}, update)
        remaining_attempts = MAX_ATTEMPTS - failed
        return jsonify({
            "error":              "Incorrect current PIN.",
            "incorrect_pin":      True,
            "attempts_remaining": remaining_attempts,
        }), 401

    # ── 3. Reject same-as-old PIN ──
    new_pin_hash = hashlib.sha256(new_pin.encode()).hexdigest()
    if new_pin == stored_payment_pin or new_pin_hash == stored_payment_pin:
        return jsonify({
            "error": "New PIN cannot be the same as your current PIN.",
            "same_pin": True,
        }), 400

    # ── 4. Update PIN (store as SHA-256 hash) and reset counters ──
    col.update_one(
        {"account_number": account_number},
        {"$set": {
            "payment_pin":               new_pin_hash,
            "pin_change_failed_attempts": 0,
            "pin_change_locked_until":   None,
            "pin_changed_at":            now_utc.isoformat(),
        }}
    )

    print(f"[SECURITY] {mask_account(account_number)}: Payment PIN changed successfully.")
    return jsonify({"message": "UPI PIN changed successfully.", "success": True}), 200

