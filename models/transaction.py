from datetime import datetime, timezone
import uuid

VALID_PAYMENT_TYPES = {"UPI", "CARD", "NET_BANKING", "WALLET", "NEFT", "RTGS", "IMPS", "BANK_TRANSFER", "BILL_PAYMENT"}
VALID_STATUSES      = {"SUCCESS", "FAILED", "PENDING"}

CHANNELS   = ["Mobile App", "Web Browser", "ATM", "POS Terminal", "USSD"]
LOCATIONS  = ["Mumbai", "Delhi", "Bangalore", "Chennai", "Hyderabad",
              "Pune", "Kolkata", "Ahmedabad", "Jaipur", "Lucknow"]


def create_transaction(
    sender_account:   str,
    receiver_name:    str,
    receiver_account: str,
    amount:           float,
    payment_type:     str   = "UPI",
    status:           str   = "SUCCESS",
    description:      str   = "",
    transaction_id:   str   = None,
    channel:          str   = None,
    location:         str   = None,
    balance_after:    float = None,
    category:         str   = "transfer",
    risk_score:       int   = 0,
    risk_level:       str   = "low",
    receiver_tag:     str   = "unknown",
    undo_window_secs: int   = 10,
) -> dict:
    """Return a new transaction document ready for DB insert."""
    import random
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    return {
        "transaction_id":   transaction_id or str(uuid.uuid4()),
        "sender_account":   sender_account.strip(),
        "receiver_name":    receiver_name.strip(),
        "receiver_account": receiver_account.strip(),
        "amount":           float(amount),
        "payment_type":     payment_type.upper() if payment_type else "UPI",
        "status":           status.upper() if status else "SUCCESS",
        "description":      description.strip(),
        "timestamp":        now,
        "is_flagged":       False,
        "fraud_reasons":    [],
        "channel":          channel or random.choice(CHANNELS),
        "location":         location or random.choice(LOCATIONS),
        "balance_after":    balance_after,
        # Extended fields
        "category":         category,
        "risk_score":       risk_score,
        "risk_level":       risk_level,
        "receiver_tag":     receiver_tag,
        "undo_expires_at":  now + timedelta(seconds=undo_window_secs),
    }


def transaction_to_dict(tx: dict) -> dict:
    """Serialize a transaction document to JSON-safe dict."""
    doc = {k: v for k, v in tx.items() if k != "_id"}
    doc["_id"] = str(tx["_id"]) if "_id" in tx else None
    if isinstance(doc.get("timestamp"), datetime):
        doc["timestamp"] = doc["timestamp"].isoformat()
    if isinstance(doc.get("undo_expires_at"), datetime):
        doc["undo_expires_at"] = doc["undo_expires_at"].isoformat()
    return doc
