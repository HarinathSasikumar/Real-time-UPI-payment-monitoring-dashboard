"""
Notification Service
- Sends SMS via Twilio (primary) or Fast2SMS (fallback).
- Always stores the notification in the `notifications` DB collection.
"""
import logging
from datetime import datetime, timezone
from config import Config
from models.user import mask_account

logger = logging.getLogger(__name__)

# Injected by app.py
_db = None


def init_notification_db(database):
    global _db
    _db = database


def _format_sms(transaction: dict, user_name: str, is_fraudulent: bool) -> str:
    """Build the SMS message body."""
    amount = transaction.get("amount", 0)
    rname  = transaction.get("receiver_name", "Unknown Receiver")
    ptype  = transaction.get("payment_type", "UPI")
    txid   = transaction.get("transaction_id", "")[:8]
    bal    = transaction.get("balance_after")
    time_  = transaction.get("timestamp", "")
    
    time_str = ""
    if hasattr(time_, "strftime"):
        time_str = time_.strftime("%I:%M %p")
    elif isinstance(time_, str):
        try:
            from dateutil.parser import parse
            time_str = parse(time_).strftime("%I:%M %p")
        except:
            time_str = time_[:5]
            
    if is_fraudulent:
        risk = str(transaction.get("risk_level", "High")).capitalize()
        return f"⚠️ Alert: ₹{amount:,.0f} debited to {rname} at {time_str}. Risk Level: {risk}. If not you, freeze your account immediately."

    masked = mask_account(transaction.get("receiver_account", "XXXXXX"))
    alert_tag = "✅ Transaction Alert"
    bal_line  = f"\nBal After: ₹{bal:,.2f}" if bal is not None else ""
    return (
        f"[BankMonitor] {alert_tag}\n"
        f"Acct: {user_name}\n"
        f"₹{amount:,.2f} sent via {ptype}\n"
        f"To: {rname} ({masked})\n"
        f"TX-ID: {txid}…\n"
        f"Time: {time_str}"
        f"{bal_line}\n"
        f"Status: {transaction.get('status', 'UNKNOWN')}"
    )


def _store_notification(phone_number: str, message: str,
                        transaction: dict, is_fraudulent: bool,
                        sent: bool):
    """Persist notification to DB so the SMS inbox can show it."""
    if _db is None:
        return
    try:
        _db["notifications"].insert_one({
            "account_number": transaction.get("sender_account", ""),
            "phone_number":   phone_number,
            "message":        message,
            "is_fraudulent":  is_fraudulent,
            "sent":           sent,
            "transaction_id": transaction.get("transaction_id", ""),
            "amount":         transaction.get("amount", 0),
            "receiver_name":  transaction.get("receiver_name", ""),
            "status":         transaction.get("status", ""),
            "timestamp":      datetime.now(timezone.utc),
        })
    except Exception as ex:
        logger.warning(f"Could not store notification: {ex}")


def send_sms(phone_number: str, transaction: dict,
             user_name: str, is_fraudulent: bool = False) -> bool:
    """
    Attempt Twilio → Fast2SMS → log-only.
    Always stores in DB regardless.
    Returns True if actually dispatched.
    """
    if not phone_number or not phone_number.strip():
        logger.warning("No phone number — SMS skipped.")
        return False

    message = _format_sms(transaction, user_name, is_fraudulent)
    sent    = False

    # ── Twilio ────────────────────────────────────────────────────────────────
    if Config.TWILIO_ACCOUNT_SID and Config.TWILIO_AUTH_TOKEN:
        try:
            from twilio.rest import Client
            client = Client(Config.TWILIO_ACCOUNT_SID, Config.TWILIO_AUTH_TOKEN)
            client.messages.create(
                body=message,
                from_=Config.TWILIO_FROM_NUMBER,
                to=phone_number,
            )
            logger.info(f"[Twilio] SMS sent to {phone_number}")
            sent = True
        except Exception as e:
            logger.error(f"[Twilio] Failed: {e}")

    # ── Fast2SMS (India fallback) ─────────────────────────────────────────────
    if not sent and Config.FAST2SMS_API_KEY:
        try:
            import requests
            payload = {
                "route":    "q",
                "message":  message,
                "language": "english",
                "flash":    0,
                "numbers":  phone_number.lstrip("+").lstrip("91"),
            }
            resp = requests.post(
                "https://www.fast2sms.com/dev/bulkV2",
                data=payload,
                headers={"authorization": Config.FAST2SMS_API_KEY},
                timeout=10,
            )
            if resp.ok:
                logger.info(f"[Fast2SMS] SMS sent to {phone_number}")
                sent = True
            else:
                logger.error(f"[Fast2SMS] Failed: {resp.text}")
        except Exception as e:
            logger.error(f"[Fast2SMS] Exception: {e}")

    # ── Fallback: log only ─────────────────────────────────────────────────────
    if not sent:
        logger.info(f"[SMS Simulation] Would send to {phone_number}:\n{message}")

    # Always store in DB (for SMS inbox)
    _store_notification(phone_number, message, transaction, is_fraudulent, sent)
    return sent
