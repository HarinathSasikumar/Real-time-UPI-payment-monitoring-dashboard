"""
Real-Time Payment Monitoring System
Flask + Flask-SocketIO (threading mode)
"""
import logging

from flask import Flask, render_template
from flask_socketio import SocketIO
from flask_cors import CORS
from config import Config

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ── Flask ─────────────────────────────────────────────────────────────────────
app = Flask(__name__)
app.config["SECRET_KEY"] = Config.SECRET_KEY
app.config["TEMPLATES_AUTO_RELOAD"] = True
CORS(app, resources={r"/api/*": {"origins": "*"}})

socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

# ── Database ──────────────────────────────────────────────────────────────────
USE_MONGO = False
db        = None

try:
    from pymongo import MongoClient
    client = MongoClient(Config.MONGO_URI, serverSelectionTimeoutMS=3000)
    client.server_info()
    db        = client[Config.DB_NAME]
    USE_MONGO = True
    logger.info(f"✅ MongoDB connected: {Config.DB_NAME}")
except Exception as e:
    logger.warning(f"⚠️  MongoDB unavailable ({type(e).__name__}). Using in-memory store.")

if not USE_MONGO:
    from db_shim import ShimClient
    db = ShimClient()[Config.DB_NAME]
    logger.info("💾 In-memory database active (demo mode — resets on restart)")

# Indexes (no-op on shim)
db["users"].create_index("account_number", unique=True)
db["transactions"].create_index([("sender_account", 1), ("timestamp", -1)])
db["notifications"].create_index([("account_number", 1), ("timestamp", -1)])

# ── Register blueprints ───────────────────────────────────────────────────────
from routes.user_routes        import user_bp,    init_routes            as init_user_routes
from routes.transaction_routes import txn_bp,     init_routes            as init_txn_routes
from routes.webhook_routes     import webhook_bp, init_webhook_routes
from routes.payment_routes     import payment_bp, init_payment_routes
from routes.undo_routes        import undo_bp,    init_undo_routes
from services.notification     import init_notification_db
from services.bank_feed        import init_feed, start_feed_monitor

init_notification_db(db)
init_user_routes(db)
init_txn_routes(db, socketio)
init_webhook_routes(db, socketio)
init_payment_routes(db, socketio)
init_undo_routes(db, socketio)
init_feed(db, socketio)

app.register_blueprint(user_bp)
app.register_blueprint(txn_bp)
app.register_blueprint(webhook_bp)
app.register_blueprint(payment_bp)
app.register_blueprint(undo_bp)

# ── Page routes ───────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/dashboard")
def dashboard():
    return render_template("dashboard.html")

# ── WebSocket events ──────────────────────────────────────────────────────────
@socketio.on("connect")
def on_connect():
    logger.info("WS client connected")

@socketio.on("disconnect")
def on_disconnect():
    logger.info("WS client disconnected")

@socketio.on("watch_account")
def on_watch_account(data):
    account = data.get("account_number", "")
    logger.info(f"Watching account: {account}")
    # Immediately push current balance to this client
    user = db["users"].find_one({"account_number": account})
    if user:
        bal          = user.get("balance", 0.0)
        auto_monitor = user.get("auto_monitor", False)
        # Push real-time balance
        socketio.emit("balance_update", {
            "account_number": account,
            "balance":        bal,
            "auto_monitor":   auto_monitor,
            "is_frozen":      user.get("is_frozen", False),
        })
        # Push auto-monitor status so topbar live-chip initialises correctly
        socketio.emit("monitor_status", {
            "account_number": account,
            "auto_monitor":   auto_monitor,
        })

# ── Start background services ─────────────────────────────────────────────────
start_feed_monitor()
logger.info("🔍 Auto-detection bank-feed monitor running")

# ── Entry point ───────────────────────────────────────────────────────────────
if __name__ == "__main__":
    logger.info("🚀 Starting on http://localhost:5000")
    socketio.run(app, host="0.0.0.0", port=5000, debug=True, allow_unsafe_werkzeug=True)
