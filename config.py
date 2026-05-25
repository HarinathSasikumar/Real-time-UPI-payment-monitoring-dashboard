import os
from dotenv import load_dotenv

load_dotenv()

class Config:
    # MongoDB
    MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
    DB_NAME   = os.getenv("DB_NAME", "bank_monitoring")

    # Flask
    SECRET_KEY = os.getenv("SECRET_KEY", "super-secret-key-change-me")
    DEBUG      = os.getenv("FLASK_DEBUG", "True").lower() == "true"

    # SMS — Twilio (primary)
    TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
    TWILIO_AUTH_TOKEN  = os.getenv("TWILIO_AUTH_TOKEN", "")
    TWILIO_FROM_NUMBER = os.getenv("TWILIO_FROM_NUMBER", "")

    # SMS — Fast2SMS (fallback / India)
    FAST2SMS_API_KEY = os.getenv("FAST2SMS_API_KEY", "")

    # Fraud thresholds
    HIGH_AMOUNT_THRESHOLD    = int(os.getenv("HIGH_AMOUNT_THRESHOLD", "50000"))
    RAPID_TX_WINDOW_SECONDS  = int(os.getenv("RAPID_TX_WINDOW_SECONDS", "60"))
    RAPID_TX_COUNT_LIMIT     = int(os.getenv("RAPID_TX_COUNT_LIMIT", "3"))
    UNKNOWN_RECEIVER_LIMIT   = int(os.getenv("UNKNOWN_RECEIVER_LIMIT", "10000"))
