"""
services/sms_parser.py
──────────────────────
Bank SMS Auto-Parser
────────────────────────────────────────────────────────────────────────
Parses the standard format of Indian bank transaction SMS alerts.
Also extracts the **real Available Balance** printed in every bank SMS
(e.g. "Avl Bal Rs.42,500.00") which is used as the authoritative balance
for the user's account — no manual input or estimation needed.

  Examples detected:
    HDFC:   "Rs.500.00 debited from A/c ..X1234 on 01-04-2026 to VPA abc@upi Ref 123456. Avl Bal Rs.49,500.00"
    SBI:    "INR 1,500.00 debited ...Acc No XX9876 ... UPI/abc@ybl Avl Bal Rs.48,000"
    ICICI:  "ICICI Bank Acct XX1234 debited with INR 750.00 on 01-Apr-26. Avl Bal INR 47,250.00"
    Axis:   "Dear Axis Bank Customer, INR 200 debited ...account ...4321. Avl Bal Rs.47,050"

Public API:
    parse_sms(text, user)  → dict | None   (returns transaction fields or None)
    extract_available_balance(text) → float | None  (extract only real balance)
"""
import re
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

# ── Amount patterns ─────────────────────────────────────────────────────────
_AMOUNT_PATTERNS = [
    r'(?:Rs\.?|INR|₹)\s*([\d,]+(?:\.\d{1,2})?)',
    r'([\d,]+(?:\.\d{1,2})?)\s*(?:rupees?|Rs\.?|INR)',
]

# ── UPI/VPA receiver patterns ────────────────────────────────────────────────
_UPI_PATTERNS = [
    r'(?:VPA|UPI[/-]?|to\s+VPA\s+|UPI\s+ID\s*:?\s*)([a-zA-Z0-9._+-]+@[a-zA-Z0-9]+)',
    r'to\s+([a-zA-Z0-9._+-]+@[a-zA-Z0-9]+)',
    r'@([a-zA-Z0-9._+-]+@[a-zA-Z0-9]+)',
]

# ── Account/reference patterns ────────────────────────────────────────────────
_ACCT_PATTERNS = [
    r'[Aa]/[Cc][\s.]*[Xx*]{1,}(\d{4})',
    r'[Aa]cc(?:ount)?[\s.#]*[Xx*]{1,}(\d{4})',
    r'[Aa]cct?[\s.]*(?:[Xx*]{1,})(\d{4})',
    r'ending\s+(?:in\s+)?(\d{4})',
    r'[Xx*]{3,}(\d{4})',
]

# ── Reference/UTR number ─────────────────────────────────────────────────────
_REF_PATTERNS = [
    r'[Rr]ef(?:\s+[Nn]o)?[.:\s]+(\w+)',
    r'UTR[.:\s]+(\w+)',
    r'Ref\s*#?\s*:?\s*(\d{6,})',
]

# ── Debit keywords ────────────────────────────────────────────────────────────
_DEBIT_KEYWORDS = re.compile(
    r'\b(?:debited|debit|paid|payment\s+of|sent|transferred)\b',
    re.IGNORECASE
)

# ── Receiver name patterns ────────────────────────────────────────────────────
_RECEIVER_PATTERNS = [
    r'to\s+(?:M/[Ss]\.?\s+|Mr\.?\s+|Mrs\.?\s+)?([A-Za-z][A-Za-z0-9 .&\'-]{2,30})(?:\s+via|\s+Ref|\s+on|\.|$)',
    r'(?:paid|transferred)\s+to\s+([A-Za-z][A-Za-z0-9 .&\'-]{2,25})',
]

# ── Payment type inference ───────────────────────────────────────────────────
def _infer_payment_type(text: str) -> str:
    tl = text.lower()
    if any(k in tl for k in ["@", "upi", "vpa", "gpay", "phonepe", "bhim"]):
        return "UPI"
    if any(k in tl for k in ["neft", "rtgs"]):
        return "NEFT" if "neft" in tl else "RTGS"
    if any(k in tl for k in ["imps"]):
        return "IMPS"
    if any(k in tl for k in ["card", "credit", "debit card"]):
        return "CARD"
    if any(k in tl for k in ["net banking", "netbanking", "internet banking"]):
        return "NET_BANKING"
    return "UPI"


# ── Available Balance patterns (printed by bank in every SMS) ────────────────
# Matches: "Avl Bal Rs.49,500.00", "Avl Bal INR 31,200", "Available Balance: 85,000.00"
# "Avl Amt Rs.12000", "Balance Rs.31,200.00"
_AVAIL_BAL_PATTERNS = [
    r'(?:Avl\.?\s*Bal|Avl\.?\s*Balance|Available\s+Bal(?:ance)?|Avl\.?\s+Amt)'
    r'[:\s]+(?:Rs\.?|INR|\u20b9)?\s*([\d,]+(?:\.\d{1,2})?)',
    r'(?:Rs\.?|INR|\u20b9)\s*([\d,]+(?:\.\d{1,2})?)\s+is\s+(?:your\s+)?(?:current\s+)?(?:account\s+)?balance',
    r'Bal(?:ance)?\s*(?:Rs\.?|INR|\u20b9)?\s*([\d,]+(?:\.\d{1,2})?)\s*$',
]


def extract_available_balance(text: str) -> float | None:
    """
    Extract the real Available Balance printed by the bank at the end of
    every transaction SMS ("Avl Bal Rs.49,500"). This IS the authoritative
    current balance straight from the bank.
    """
    for pat in _AVAIL_BAL_PATTERNS:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            raw = m.group(1).replace(",", "")
            try:
                val = float(raw)
                if val >= 0:
                    return val
            except ValueError:
                pass
    return None


def _extract_amount(text: str) -> float | None:
    for pat in _AMOUNT_PATTERNS:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            raw = m.group(1).replace(",", "")
            try:
                return float(raw)
            except ValueError:
                pass
    return None


def _extract_upi_id(text: str) -> str | None:
    for pat in _UPI_PATTERNS:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return m.group(1)
    return None


def _extract_receiver_name(text: str, upi_id: str | None) -> str:
    if upi_id:
        # Derive a display name from UPI handle  e.g. "john.doe@ybl" → "John Doe"
        handle = upi_id.split("@")[0]
        name   = handle.replace(".", " ").replace("_", " ").replace("-", " ").title()
        if len(name) >= 2:
            return name
    for pat in _RECEIVER_PATTERNS:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return m.group(1).strip().title()
    return "Unknown Payee"


def _extract_ref(text: str) -> str | None:
    for pat in _REF_PATTERNS:
        m = re.search(pat, text)
        if m:
            return m.group(1)
    return None


# ── Main public function ──────────────────────────────────────────────────────
def parse_sms(text: str, account_hint: str = "") -> dict | None:
    """
    Parse a bank debit SMS and return a dict of transaction fields, or None
    if the SMS doesn't look like a debit transaction.

    Return shape:
      {
        "amount":           float,
        "receiver_name":    str,
        "receiver_account": str,   # UPI ID or last-4 of acct
        "payment_type":     str,
        "transaction_id":   str | None,
        "description":      str,
        "source":           "sms",
      }
    """
    if not text or not isinstance(text, str):
        return None

    # Must look like a debit message
    if not _DEBIT_KEYWORDS.search(text):
        logger.debug("SMS has no debit keyword — skipped")
        return None

    amount = _extract_amount(text)
    if not amount or amount <= 0:
        logger.debug("No amount found in SMS")
        return None

    upi_id       = _extract_upi_id(text)
    receiver_acc = upi_id or account_hint or "unknown@upi"
    receiver_name= _extract_receiver_name(text, upi_id)
    payment_type = _infer_payment_type(text)
    ref          = _extract_ref(text)
    description  = f"Auto-parsed from SMS" + (f" (Ref: {ref})" if ref else "")

    logger.info(f"[SMSParser] Parsed: ₹{amount} → {receiver_name} via {payment_type}")

    # Extract the real Available Balance from the SMS if present
    avail_bal = extract_available_balance(text)
    if avail_bal is not None:
        logger.info(f"[SMSParser] Real bank balance from SMS: ₹{avail_bal:,.2f}")

    return {
        "amount":              amount,
        "receiver_name":       receiver_name,
        "receiver_account":    receiver_acc,
        "payment_type":        payment_type,
        "transaction_id":      ref,
        "description":         description,
        "source":              "sms",
        "available_balance":   avail_bal,   # Real bank balance (or None if not in SMS)
    }
