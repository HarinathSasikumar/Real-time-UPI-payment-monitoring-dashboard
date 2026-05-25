"""
Fraud Detection Service — Enhanced rule-based engine.

New capabilities:
  - compute_risk_score(tx, user) → int 0-100
  - classify_receiver(tx, user)  → "trusted" | "unknown" | "risky"
  - analyze(tx, user)            → (is_flagged, reasons)
  - Full result also attaches risk_score, risk_level, receiver_tag to tx dict
"""
from datetime import datetime, timezone, timedelta
from config import Config


class FraudDetector:
    def __init__(self, db):
        self.db      = db
        self.txn_col = db["transactions"]

    # ── Helper: per-account threshold with global fallback ────────────────────
    def _thresh(self, user: dict, key: str, global_val):
        override = (user.get("fraud_threshold_override") or {}).get(key)
        return override if override is not None else global_val

    # ─────────────────────────────────────────────────────────────────────────
    # RECEIVER CLASSIFICATION
    # ─────────────────────────────────────────────────────────────────────────
    def classify_receiver(self, transaction: dict, user: dict) -> str:
        """
        Classify the receiver of this transaction as:
          "trusted"  → in known_receivers list and frequent (≥3 past transactions)
          "unknown"  → first time sending to this receiver
          "risky"    → high amount to a new/infrequent receiver OR odd hours
        """
        receiver_acct   = transaction.get("receiver_account", "")
        amount          = transaction.get("amount", 0)
        known_receivers = user.get("known_receivers", [])
        acct            = transaction.get("sender_account", "")

        is_known = receiver_acct in known_receivers

        # Count past successful transactions to this specific receiver
        freq = 0
        if is_known:
            freq = self.txn_col.count_documents({
                "sender_account":   acct,
                "receiver_account": receiver_acct,
                "status":           "SUCCESS",
            })

        # Odd-hours check (11 PM – 5 AM IST)
        hour_utc = datetime.now(timezone.utc).hour
        hour_ist = (hour_utc + 5) % 24

        high_thresh = self._thresh(user, "high_amount", Config.HIGH_AMOUNT_THRESHOLD)

        if not is_known:
            if amount >= high_thresh or (hour_ist >= 23 or hour_ist < 5):
                return "risky"
            return "unknown"

        # Known receiver
        if freq >= 3:
            return "trusted"

        # Known but infrequent + high amount → risky
        if amount >= high_thresh:
            return "risky"

        return "unknown"

    # ─────────────────────────────────────────────────────────────────────────
    # RISK SCORE  (0 – 100)
    # ─────────────────────────────────────────────────────────────────────────
    def compute_risk_score(self, transaction: dict, user: dict) -> int:
        """
        Compute a 0–100 risk score for this transaction.
        Breakdown:
          Amount factor      →  0–35 pts
          Receiver type      →  0–25 pts
          Time of day        →  0–20 pts
          Rapid-tx spike     →  0–15 pts
          Round large amount →   5 pts
        """
        score  = 0
        amount = transaction.get("amount", 0)
        acct   = transaction.get("sender_account", "")

        high_thresh = self._thresh(user, "high_amount", Config.HIGH_AMOUNT_THRESHOLD)

        # ── Amount factor (max 35 pts) ───────────────────────────────────────
        if amount >= high_thresh * 2:
            score += 35
        elif amount >= high_thresh:
            score += 25
        elif amount >= high_thresh * 0.5:
            score += 15
        elif amount >= 10000:
            score += 8
        elif amount >= 5000:
            score += 4

        # ── Receiver factor (max 25 pts) ─────────────────────────────────────
        tag = self.classify_receiver(transaction, user)
        if tag == "risky":
            score += 25
        elif tag == "unknown":
            score += 15
        else:   # trusted
            score += 0

        # ── Time of day (max 20 pts) ─────────────────────────────────────────
        hour_utc = datetime.now(timezone.utc).hour
        hour_ist = (hour_utc + 5) % 24
        if hour_ist >= 23 or hour_ist < 5:
            score += 20
        elif hour_ist >= 22 or hour_ist < 6:
            score += 10

        # ── Rapid transactions in window (max 15 pts) ─────────────────────────
        window_sec   = self._thresh(user, "rapid_tx_window", Config.RAPID_TX_WINDOW_SECONDS)
        tx_limit     = self._thresh(user, "rapid_tx_limit",  Config.RAPID_TX_COUNT_LIMIT)
        window_start = datetime.now(timezone.utc) - timedelta(seconds=window_sec)
        recent_count = self.txn_col.count_documents({
            "sender_account": acct,
            "timestamp":      {"$gte": window_start},
        })
        if recent_count >= tx_limit * 2:
            score += 15
        elif recent_count >= tx_limit:
            score += 10
        elif recent_count >= tx_limit - 1:
            score += 5

        # ── Round large amount (5 pts) ────────────────────────────────────────
        if amount >= 10000 and amount % 1000 == 0:
            score += 5

        return min(score, 100)

    @staticmethod
    def risk_level(score: int) -> str:
        if score >= 70:
            return "high"
        elif score >= 35:
            return "medium"
        return "low"

    # ─────────────────────────────────────────────────────────────────────────
    # MAIN ANALYSE  — unchanged rule logic + now also sets risk fields on tx
    # ─────────────────────────────────────────────────────────────────────────
    def analyze(self, transaction: dict, user: dict) -> tuple:
        """
        Returns (is_flagged: bool, reasons: list[str]).
        SIDE-EFFECT: sets transaction["risk_score"], ["risk_level"], ["receiver_tag"].
        """
        reasons = []
        amount  = transaction["amount"]
        status  = transaction.get("status", "SUCCESS")
        acct    = transaction["sender_account"]

        # ── Rule 1: High transaction amount ──────────────────────────────────
        high_thresh = self._thresh(user, "high_amount", Config.HIGH_AMOUNT_THRESHOLD)
        if amount >= high_thresh:
            reasons.append(
                f"HIGH_AMOUNT: ₹{amount:,.2f} exceeds threshold ₹{high_thresh:,}"
            )

        # ── Rule 2: Rapid transactions in short window ────────────────────────
        window_sec   = self._thresh(user, "rapid_tx_window", Config.RAPID_TX_WINDOW_SECONDS)
        tx_limit     = self._thresh(user, "rapid_tx_limit",  Config.RAPID_TX_COUNT_LIMIT)
        window_start = datetime.now(timezone.utc) - timedelta(seconds=window_sec)
        recent_count = self.txn_col.count_documents({
            "sender_account": acct,
            "timestamp":      {"$gte": window_start},
        })
        if recent_count >= tx_limit:
            reasons.append(
                f"RAPID_TRANSACTIONS: {recent_count + 1} transactions in "
                f"{window_sec}s (limit {tx_limit})"
            )

        # ── Rule 3: Unknown receiver with significant amount ──────────────────
        unknown_thresh  = self._thresh(user, "unknown_receiver", Config.UNKNOWN_RECEIVER_LIMIT)
        known_receivers = user.get("known_receivers", [])
        receiver_acct   = transaction.get("receiver_account", "")
        if receiver_acct not in known_receivers and amount >= unknown_thresh:
            tail = receiver_acct[-4:] if len(receiver_acct) >= 4 else receiver_acct
            reasons.append(
                f"UNKNOWN_RECEIVER: ₹{amount:,.2f} to new receiver (…{tail})"
            )

        # ── Rule 4: After-hours large transaction (11 PM – 5 AM IST) ─────────
        hour_utc = datetime.now(timezone.utc).hour
        hour_ist = (hour_utc + 5) % 24
        if (hour_ist >= 23 or hour_ist < 5) and amount >= 20000:
            reasons.append(
                f"ODD_HOURS: Large transfer ₹{amount:,.2f} at {hour_ist:02d}:xx IST"
            )

        # ── Rule 5: Failed transaction spike (3+ FAILED in 10 min) ───────────
        if status == "FAILED":
            spike_window = datetime.now(timezone.utc) - timedelta(minutes=10)
            failed_count = self.txn_col.count_documents({
                "sender_account": acct,
                "status":         "FAILED",
                "timestamp":      {"$gte": spike_window},
            })
            if failed_count >= 2:
                reasons.append(
                    f"FAILED_SPIKE: {failed_count + 1} FAILED transactions in 10 min"
                )

        # ── Rule 6: Round-number large amount ────────────────────────────────
        if amount >= 10000 and amount % 1000 == 0:
            reasons.append(
                f"ROUND_AMOUNT: ₹{amount:,.0f} is a suspiciously round large amount"
            )

        # ── Enrich transaction with risk metadata ─────────────────────────────
        receiver_tag            = self.classify_receiver(transaction, user)
        score                   = self.compute_risk_score(transaction, user)
        level                   = FraudDetector.risk_level(score)

        transaction["receiver_tag"] = receiver_tag
        transaction["risk_score"]   = score
        transaction["risk_level"]   = level

        # Rule 7: Risky receiver tag pushes flag
        if receiver_tag == "risky" and amount >= 5000:
            reasons.append(
                f"RISKY_RECEIVER: ₹{amount:,.2f} sent to receiver tagged as risky"
            )

        # Rule 8: If the overall risk score is high, it must be flagged
        if level == "high" and f"HIGH_RISK_SCORE: Calculated risk score is {score}/100" not in reasons:
            reasons.append(f"HIGH_RISK_SCORE: Calculated risk score is {score}/100 (High Risk)")

        # Rule 9: New Device / Location Detection
        loc = transaction.get("location", "").strip()
        if loc:
            known_locations = user.get("known_locations", [])
            if loc not in known_locations:
                reasons.append(f"NEW_LOCATION: Transaction initiated from an unrecognized location/device: {loc}")

        is_flagged = len(reasons) > 0
        return is_flagged, reasons
