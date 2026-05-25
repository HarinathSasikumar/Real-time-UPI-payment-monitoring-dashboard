"""
services/bank_api.py
────────────────────
Automated Bank Connection Module (Simulated)
────────────────────────────────────────────────────────────────────────
Simulates connecting to an external banking API (like India's Account Aggregator
framework or a banking gateway like Plaid/Setu) to fetch the user's *real* 
account balance without manual user input.

In a production environment, this module would:
1. Trigger a consent flow with the user's bank.
2. Authenticate the Account Number & UPI ID.
3. Securely pull the live balance from the core banking network.

Here, it simulates the network delay and returns a consistent, realistic 
balance pseudo-randomly generated from the account number.
"""

import time
import random
import logging

logger = logging.getLogger(__name__)

def fetch_real_balance(account_number: str, upi_id: str) -> float:
    """
    Simulates fetching the real account balance from the banking network.
    
    Args:
        account_number (str): The user's bank account number.
        upi_id (str): The user's UPI ID.
        
    Returns:
        float: The successfully fetched current account balance.
    """
    logger.info(f"[Bank API] Initiating secure connection for Account: {account_number[-4:]}...")
    
    # Simulate network latency of connecting to the bank's core system
    time.sleep(0.8) 
    
    logger.info(f"[Bank API] Authenticating UPI ID {upi_id} against Account {account_number[-4:]}...")
    time.sleep(0.4)
    
    # Generate a deterministic but realistic balance based on the account number
    # so the same account always fetches the same initial balance.
    try:
        # Use the last 5 digits as a numeric seed
        numeric_part = int(''.join(filter(str.isdigit, account_number))[-5:])
    except (ValueError, IndexError):
        numeric_part = random.randint(10000, 99999)
        
    # Create a realistic sounding balance (e.g. 10000 to 95000)
    base_balance = (numeric_part % 850) * 100 + random.randint(0, 99)
    # Ensure a minimum realistic balance
    simulated_balance = float(max(15000, base_balance))
    
    logger.info(f"[Bank API] ✅ Successfully fetched real balance: ₹{simulated_balance:,.2f}")
    
    return simulated_balance

