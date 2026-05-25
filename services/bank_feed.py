"""
services/bank_feed.py
─────────────────────
Automatic Background Bank-Feed Monitor
────────────────────────────────────────────────────────────────────────
This module simulates what a real bank integration would do:

  Real world:
    Bank SMS → your phone → this app parses it → dashboard updates

  Simulated here:
    Background thread watches each registered account → generates
    realistic transactions at random intervals → pushes via WebSocket
    → dashboard updates instantly, balance refreshes, SMS alerts fire.

  The monitor respects:
    • Whether the account has auto_monitor enabled (per user flag)
    • Account freeze (no auto-TX while frozen)
    • Configurable min/max interval per account

Public API (called from app.py):
    start_feed_monitor(db, socketio)   — start the daemon thread
    stop_feed_monitor()                — graceful shutdown
"""
import logging
import random
import string
import threading
import time
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# ── State ─────────────────────────────────────────────────────────────────────
_running  = False
_thread   = None
_db       = None
_socketio = None

# Realistic UPI/bank payee pool
_PAYEES = [
    ("Amazon Pay",       "9876543210@okaxis",   (50,   5000)),
    ("Swiggy",           "swiggy@icici",         (80,    800)),
    ("Zomato",           "zomato@kotak",         (80,    900)),
    ("Netflix India",    "netflix@paytm",        (149,   649)),
    ("Reliance JIO",     "jio@axisbank",         (149,   999)),
    ("Electricity Bill", "tangedco@sbi",         (300,  3500)),
    ("Water Bill",       "cmwssb@icici",         (100,   800)),
    ("Ola Cabs",         "ola@axisbank",         (80,    600)),
    ("Uber India",       "uber@razorpay",        (80,    700)),
    ("Flipkart",         "flipkart@ybl",         (200, 12000)),
    ("BookMyShow",       "bms@paytm",            (200,  1200)),
    ("IRCTC",            "irctc@axisbank",       (200,  4000)),
    ("Paytm Wallet",     "paytm@paytm",          (50,  2000)),
    ("PhonePe",          "phonepe@ybl",          (50,  5000)),
    ("Google Pay",       "gpay@oksbi",           (10,  3000)),
    ("Myntra",           "myntra@icici",         (300,  8000)),
    ("BESCOM",           "bescom@kotak",         (300,  4000)),
    ("Medical Store",    "medplus@upi",          (50,  2000)),
    ("Unknown Vendor",   "VNDR" + "".join(random.choices(string.digits, k=6)), (100, 80000)),
]

_CHANNELS   = ["Google Pay", "PhonePe", "Paytm", "BHIM UPI", "Net Banking", "Credit Card"]
_LOCATIONS  = ["Mumbai", "Delhi", "Bangalore", "Chennai", "Hyderabad",
               "Pune", "Kolkata", "Ahmedabad", "Jaipur", "Lucknow"]


# ── Bootstrap ─────────────────────────────────────────────────────────────────
def init_feed(database, sio):
    global _db, _socketio
    _db       = database
    _socketio = sio


def start_feed_monitor():
    """Start the background bank-feed daemon thread."""
    global _running, _thread
    if _running:
        return
    _running = True
    _thread  = threading.Thread(target=_monitor_loop, daemon=True, name="BankFeedMonitor")
    _thread.start()
    logger.info("🏦 Bank-feed monitor started")


def stop_feed_monitor():
    global _running
    _running = False
    logger.info("🏦 Bank-feed monitor stopped")


# ── Main loop ─────────────────────────────────────────────────────────────────
def _monitor_loop():
    """
    Every few seconds, check all registered users who have auto_monitor=True.
    For each qualifying user, maybe fire a realistic auto-transaction.
    """
    while _running:
        try:
            _tick()
        except Exception as e:
            logger.warning(f"[BankFeed] tick error: {e}")
        time.sleep(5)           # check cycle: every 5 s


def _tick():
    if _db is None:
        return

    users = list(_db["users"].find({}))
    for user in users:
        if not user.get("auto_monitor", False):
            continue
        if user.get("is_frozen", False):
            continue

        # Random chance: fire a transaction this tick (~25% chance per cycle)
        if random.random() > 0.25:
            continue

        _fire_auto_transaction(user)


def _fire_auto_transaction(user):
    """Inject one realistic auto-detected transaction for the user."""
    from routes.transaction_routes import _process_transaction   # lazy import avoids circular

    acct    = user["account_number"]
    payee   = random.choice(_PAYEES)
    rname   = payee[0]
    racct   = payee[1]
    lo, hi  = payee[2]
    amount  = round(random.uniform(lo, hi), 2)
    channel = random.choice(_CHANNELS)
    loc     = random.choice(_LOCATIONS)
    ptype   = _infer_payment_type(channel)
    status  = random.choices(
        ["SUCCESS", "PENDING", "FAILED"],
        weights=[75, 15, 10]
    )[0]

    try:
        # Re-fetch latest user state (balance may have changed)
        fresh_user = _db["users"].find_one({"account_number": acct}) or user
        current_bal = fresh_user.get("balance", 0.0)
        
        # Simulate the bank's internal calculation
        target_bank_balance = max(0.0, current_bal - amount) if status == "SUCCESS" else current_bal

        _process_transaction(
            sender_account   = acct,
            receiver_name    = rname,
            receiver_account = racct,
            amount           = amount,
            payment_type     = ptype,
            status           = status,
            description      = f"Auto-detected via {channel}",
            channel          = channel,
            location         = loc,
            user             = fresh_user,
            bank_balance     = target_bank_balance if status == "SUCCESS" else None
        )
        logger.info(f"[AutoSync] {acct} → ₹{amount} (New Bank Balance: ₹{target_bank_balance:,.2f})")
    except Exception as e:
        logger.warning(f"[AutoTX] failed for {acct}: {e}")


def _infer_payment_type(channel: str) -> str:
    mapping = {
        "Google Pay":    "UPI",
        "PhonePe":       "UPI",
        "BHIM UPI":      "UPI",
        "Paytm":         "WALLET",
        "Net Banking":   "NET_BANKING",
        "Credit Card":   "CARD",
    }
    return mapping.get(channel, "UPI")


# ── Enable / disable auto-monitor for a specific account ─────────────────────
def set_auto_monitor(account_number: str, enabled: bool):
    """Toggle auto-monitoring for an account. Called from user_routes."""
    if _db is None:
        return
    _db["users"].update_one(
        {"account_number": account_number},
        {"$set": {"auto_monitor": enabled}}
    )
    state = "ENABLED" if enabled else "DISABLED"
    logger.info(f"[AutoMonitor] {account_number}: {state}")
    # Emit status update via WebSocket
    if _socketio:
        _socketio.emit("monitor_status", {
            "account_number": account_number,
            "auto_monitor":   enabled,
        })
