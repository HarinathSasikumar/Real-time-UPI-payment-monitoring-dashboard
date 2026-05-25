from datetime import datetime, timezone

try:
    from bson import ObjectId
except ImportError:
    from db_shim import ObjectId


def create_user(account_number, upi_id, phone_number, name, email="", balance=50000.0):
    """Return a new user document ready for MongoDB/shim insert."""
    return {
        "account_number":        account_number.strip(),
        "upi_id":                upi_id.strip(),
        "phone_number":          phone_number.strip(),
        "name":                  name.strip(),
        "email":                 email.strip(),
        "monitoring_enabled":    True,
        "is_frozen":             False,
        "created_at":            datetime.now(timezone.utc),
        "known_receivers":       [],
        "balance":               float(balance),
        # 4-digit PIN for APP LOGIN authentication (default 1234)
        "login_pin":             "1234",
        "login_failed_attempts": 0,
        "login_locked_until":    None,
        # 4-digit PIN for PAYMENT authentication (default 1234)
        "payment_pin":           "1234",
        # PIN lockout: attempt counter resets on correct PIN
        "pin_failed_attempts":   0,
        "pin_locked_until":      None,
        # Per-account fraud threshold overrides (None = use global config)
        "fraud_threshold_override": {
            "high_amount":       None,
            "rapid_tx_window":   None,
            "rapid_tx_limit":    None,
            "unknown_receiver":  None,
        },
    }


def mask_account(account_number: str) -> str:
    """Return masked version: last 4 digits visible."""
    if len(account_number) <= 4:
        return "****"
    return "X" * (len(account_number) - 4) + account_number[-4:]


def mask_mobile(phone: str) -> str:
    """Mask mobile number: show first 2 and last 2 digits only."""
    p = phone.strip().lstrip("+")
    if len(p) <= 4:
        return "****"
    return p[:2] + "*" * (len(p) - 4) + p[-2:]


def user_to_dict(user: dict) -> dict:
    """Serialize a MongoDB user document to JSON-safe dict."""
    doc = {k: v for k, v in user.items() if k != "_id"}
    doc["_id"] = str(user["_id"]) if "_id" in user else None
    if isinstance(doc.get("created_at"), datetime):
        doc["created_at"] = doc["created_at"].isoformat()
    return doc
