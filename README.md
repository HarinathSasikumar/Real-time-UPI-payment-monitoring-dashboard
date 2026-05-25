<<<<<<< HEAD
# 💎 BankMonitor — Real-Time Payment Monitoring & UPI Dashboard

=======
# Real-time-UPI-payment-monitoring-dashboard
Real-time UPI payment monitoring dashboard with fraud detection, SMS alerts, QR pay, bill payments, and a secure Google Pay-style PIN system — built with Flask, MongoDB &amp; Socket.IO
### Medium Description (for portfolio / LinkedIn / resume)
**BankMonitor** is a full-stack fintech web application that simulates a real-world digital banking dashboard.
It supports real-time transaction monitoring, multi-method UPI payments (QR scan, mobile number, bill pay, bank transfer),
live fraud detection with automatic SMS alerts, and a secure multi-step UPI PIN management system identical to Google Pay.
**Key technical highlights:**
- WebSocket-powered live dashboard — balance and transactions update in real time without page refresh
- SHA-256 encrypted PIN storage with 3-attempt brute-force lockout
- Rule-based fraud detection engine that risk-scores every transaction (0–100)
- 10-second transaction undo window for accidental payments
- SMS webhook integration for automatic balance sync from real bank messages
- Single Page Application (SPA) built in vanilla JS with smooth page transitions
**Tech stack:** Python Flask · MongoDB · Socket.IO · HTML/CSS/JavaScript
---
### Long Description (for project report / documentation intro)
**BankMonitor** is a comprehensive real-time payment monitoring and UPI banking simulation platform
designed to demonstrate production-grade fintech engineering practices. The system provides users with
a unified dashboard to monitor, manage, and secure their financial transactions across multiple payment channels.
The application is built on a Python Flask backend with MongoDB for persistent storage and Socket.IO for
bidirectional real-time communication. The frontend is a Single Page Application (SPA) featuring a dark-themed,
premium fintech UI with smooth animations, micro-interactions, and a fully responsive layout.
#### Core Capabilities
**Payment Processing** — Supports four distinct payment flows: QR code scanning (via browser camera + jsQR),
mobile-to-mobile UPI transfer, utility bill payments (electricity, gas, water, DTH, broadband, insurance, EMI),
and IFSC-based bank-to-bank transfers with real bank name resolution.
**Fraud Detection** — A real-time fraud detection engine analyzes every transaction against configurable rules
(high-amount threshold, rapid-fire detection, unknown receiver flagging, odd-hour alerts, round-amount detection).
Each transaction receives a composite risk score (0–100) and a risk level (low/medium/high/critical).
Flagged transactions trigger instant in-app alerts and SMS notifications.
**Security** — The UPI PIN system mirrors Google Pay's 3-step verification flow: current PIN verification,
new PIN entry, and confirmation. PINs are stored as SHA-256 hashes, and all payment endpoints perform dual
plaintext/hash verification to maintain backward compatibility. All PIN entry points enforce a 3-attempt
brute-force lockout with a 5-minute cooldown.
**Real-Time Sync** — Users can paste any bank SMS message to instantly extract and sync their authoritative
"Available Balance" from the bank. The system uses WebSockets to push balance and transaction updates
to all connected sessions live, without polling or page refresh.
**Transaction Safety** — Every payment initiates as a PENDING transaction with a 10-second undo window,
allowing users to cancel accidental payments before they are finalized to SUCCESS status.
---
### Tags / Keywords
`python` `flask` `mongodb` `socketio` `fintech` `upi` `banking-dashboard` `fraud-detection`
`real-time` `websocket` `payment-gateway` `sha256` `qr-payment` `sms-alerts` `spa`
`full-stack` `javascript` `html-css` `portfolio-project`
# 💎 BankMonitor — Real-Time Payment Monitoring & UPI Dashboard
>>>>>>> 2ffe5ee639ad582267ad8c7874f59b7e0563e5bd
![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.x-000000?style=for-the-badge&logo=flask&logoColor=white)
![MongoDB](https://img.shields.io/badge/MongoDB-6.x-47A248?style=for-the-badge&logo=mongodb&logoColor=white)
![Socket.IO](https://img.shields.io/badge/Socket.IO-4.7-010101?style=for-the-badge&logo=socketdotio&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge)
<<<<<<< HEAD

> **A premium, real-time banking dashboard** with fraud detection, UPI payments, SMS alerts, and a secure Google Pay-style PIN change flow — all built on Python Flask + MongoDB.

---

## 📸 Features at a Glance

| Feature | Description |
|---|---|
| 🏦 **Real-Time Balance Sync** | Paste any bank SMS to instantly sync your exact live balance |
| 💸 **UPI / QR Pay** | Scan QR codes or enter mobile numbers to send money instantly |
| 📱 **Send to Mobile** | Transfer money to any 10-digit mobile number via UPI |
| 📑 **Bill Payments** | Pay electricity, water, gas, broadband, DTH, recharge & more |
| 🏛️ **Bank Transfer** | NEFT/IMPS transfers via IFSC code with real bank name lookup |
| 🚨 **Fraud Detection** | Real-time AI-powered fraud scoring with instant SMS alerts |
| 🧊 **Emergency Freeze** | One-click account freeze blocks ALL outgoing payments instantly |
| 🔐 **Secure UPI PIN** | Google Pay-style 3-step PIN change with SHA-256 encryption |
| 📊 **Analytics Dashboard** | Donut charts, trend lines, payment type breakdowns |
| ↩️ **Undo Window** | 10-second undo window on every payment (PENDING → SUCCESS) |
| 🔔 **SMS Inbox** | Live notification inbox for all transaction alerts |
| 👤 **Session Security** | Auto-logout after 2-minute inactivity + brute-force lockout |

---

## 🏗️ Project Structure

=======
> **A premium, real-time banking dashboard** with fraud detection, UPI payments, SMS alerts, and a secure Google Pay-style PIN change flow — all built on Python Flask + MongoDB.
---
## 📸 Features at a Glance
|
 Feature 
|
 Description 
|
|
---
|
---
|
|
 🏦 
**
Real-Time Balance Sync
**
|
 Paste any bank SMS to instantly sync your exact live balance 
|
|
 💸 
**
UPI / QR Pay
**
|
 Scan QR codes or enter mobile numbers to send money instantly 
|
|
 📱 
**
Send to Mobile
**
|
 Transfer money to any 10-digit mobile number via UPI 
|
|
 📑 
**
Bill Payments
**
|
 Pay electricity, water, gas, broadband, DTH, recharge & more 
|
|
 🏛️ 
**
Bank Transfer
**
|
 NEFT/IMPS transfers via IFSC code with real bank name lookup 
|
|
 🚨 
**
Fraud Detection
**
|
 Real-time AI-powered fraud scoring with instant SMS alerts 
|
|
 🧊 
**
Emergency Freeze
**
|
 One-click account freeze blocks ALL outgoing payments instantly 
|
|
 🔐 
**
Secure UPI PIN
**
|
 Google Pay-style 3-step PIN change with SHA-256 encryption 
|
|
 📊 
**
Analytics Dashboard
**
|
 Donut charts, trend lines, payment type breakdowns 
|
|
 ↩️ 
**
Undo Window
**
|
 10-second undo window on every payment (PENDING → SUCCESS) 
|
|
 🔔 
**
SMS Inbox
**
|
 Live notification inbox for all transaction alerts 
|
|
 👤 
**
Session Security
**
|
 Auto-logout after 2-minute inactivity + brute-force lockout 
|
---
## 🏗️ Project Structure
>>>>>>> 2ffe5ee639ad582267ad8c7874f59b7e0563e5bd
```
Bank montoring/
├── app.py                    # Flask application entry point + SocketIO setup
├── config.py                 # Environment config (MongoDB URI, secrets)
├── db_shim.py                # MongoDB connection helper / shim layer
├── requirements.txt          # Python dependencies
├── .env.example              # Example environment variables
│
├── models/
│   ├── user.py               # User document schema & helpers
│   └── transaction.py        # Transaction document schema & helpers
│
├── routes/
│   ├── user_routes.py        # Register, login, profile, freeze, PIN change
│   ├── transaction_routes.py # Add transaction, history, QR pay, simulations
│   ├── payment_routes.py     # Mobile pay, bill pay, bank transfer
│   ├── webhook_routes.py     # SMS webhook receiver for auto balance sync
│   └── undo_routes.py        # Transaction undo / cancellation logic
│
├── services/
│   ├── fraud_detection.py    # Rule-based fraud scoring engine
│   ├── notification.py       # SMS alert dispatcher
│   └── bank_feed.py          # Real balance fetch / bank API simulation
│
├── templates/
│   ├── index.html            # Landing page (registration + login)
│   └── dashboard.html        # Main SPA dashboard (all pages)
│
└── static/
    ├── css/style.css         # Full design system (dark fintech theme)
    └── js/dashboard.js       # All frontend logic (SPA, WebSocket, charts)
```
<<<<<<< HEAD

---

## 🚀 Quick Start

### Prerequisites

- Python 3.10+
- MongoDB (local or Atlas)
- `pip` package manager

### Installation

=======
---
## 🚀 Quick Start
### Prerequisites
- Python 3.10+
- MongoDB (local or Atlas)
- `pip` package manager
### Installation
>>>>>>> 2ffe5ee639ad582267ad8c7874f59b7e0563e5bd
```bash
# 1. Clone the repository
git clone https://github.com/your-username/bankmonitor.git
cd bankmonitor
<<<<<<< HEAD

=======
>>>>>>> 2ffe5ee639ad582267ad8c7874f59b7e0563e5bd
# 2. Create and activate a virtual environment
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS/Linux
<<<<<<< HEAD

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment variables
copy .env.example .env
# Edit .env with your MongoDB URI and secret key

# 5. Start the server
python app.py
```

Visit **http://localhost:5000** to open the dashboard.

---

## ⚙️ Environment Variables

Create a `.env` file based on `.env.example`:

=======
# 3. Install dependencies
pip install -r requirements.txt
# 4. Configure environment variables
copy .env.example .env
# Edit .env with your MongoDB URI and secret key
# 5. Start the server
python app.py
```
Visit **http://localhost:5000** to open the dashboard.
---
## ⚙️ Environment Variables
Create a `.env` file based on `.env.example`:
>>>>>>> 2ffe5ee639ad582267ad8c7874f59b7e0563e5bd
```env
MONGO_URI=mongodb://localhost:27017/bankmonitor
SECRET_KEY=your-super-secret-key-here
FLASK_ENV=development
SMS_API_KEY=optional_sms_api_key
```
<<<<<<< HEAD

---

## 🔐 Security Architecture

### UPI PIN System

=======
---
## 🔐 Security Architecture
### UPI PIN System
>>>>>>> 2ffe5ee639ad582267ad8c7874f59b7e0563e5bd
```
User Input (4-digit PIN)
        │
        ▼
   SHA-256 Hash
        │
        ▼
  Stored in MongoDB  ←──── All payments verify against hash
```
<<<<<<< HEAD

=======
>>>>>>> 2ffe5ee639ad582267ad8c7874f59b7e0563e5bd
- **Step 1** — User enters current PIN (verified against stored SHA-256 hash)
- **Step 2** — User sets new PIN
- **Step 3** — User confirms new PIN
- **Success** — New PIN hashed with SHA-256 and stored securely
<<<<<<< HEAD

### Brute-Force Protection

All PIN entry points (login, payment, PIN change) share the same lockout system:

| Event | Limit | Lockout Duration |
|---|---|---|
| Wrong login PIN | 3 attempts | 5 minutes |
| Wrong payment PIN | 3 attempts | 5 minutes |
| Wrong PIN change attempt | 3 attempts | 5 minutes |

---

## 💳 API Reference

### Authentication & Users

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/register` | Register a new bank account |
| `POST` | `/api/login` | Authenticate with account number + PIN |
| `GET` | `/api/user/<account>` | Get user profile |
| `POST` | `/api/freeze` | Toggle emergency account freeze |
| `POST` | `/api/user/<account>/change-pin` | Change UPI/payment PIN securely |
| `PATCH` | `/api/user/<account>/balance` | Sync real bank balance |

### Transactions

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/transaction` | Submit a new transaction |
| `GET` | `/api/transactions/<account>` | Get transaction history |
| `GET` | `/api/transaction/<tx_id>` | Get single transaction |
| `GET` | `/api/stats/<account>` | Get analytics / spending stats |

### Payments

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/pay/qr` | QR / mobile UPI payment |
| `POST` | `/api/pay/mobile` | Send money to mobile number |
| `POST` | `/api/pay/bills` | Pay utility / recharge bills |
| `POST` | `/api/pay/bank-transfer` | Transfer via IFSC (NEFT/IMPS) |

### Utilities

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/simulate` | Simulate a random transaction |
| `POST` | `/api/simulate/burst` | Fire 5 rapid transactions (stress test) |
| `GET` | `/api/notifications/<account>` | SMS alert inbox |
| `POST` | `/api/undo/<tx_id>` | Undo / cancel within 10-second window |

---

## 🧠 Fraud Detection Engine

The `FraudDetector` service analyzes each transaction in real time using multiple rules:

| Rule | Description |
|---|---|
| **High Amount** | Flags transfers above the configured threshold (default: ₹50,000) |
| **Rapid Transactions** | Flags >3 transactions within 60 seconds |
| **Unknown Receiver** | Flags large amounts sent to new/unrecognized receivers |
| **Odd Hours** | Flags transactions between 12 AM – 4 AM |
| **Round Amount** | Flags suspicious round-figure amounts |

Each transaction receives a **risk score (0–100)** and a **risk level** (low / medium / high / critical).

---

## 📡 Real-Time Features (WebSocket)

The dashboard maintains a live Socket.IO connection for:

| Event | Payload |
|---|---|
| `new_transaction` | Full transaction details + fraud flags + balance |
| `balance_update` | Updated account balance |
| `monitor_status` | Auto-monitor toggle changes |
| `transaction_finalized` | PENDING → SUCCESS after undo window expires |

---

## 🎨 UI Pages

The frontend is a **Single Page Application** (SPA) with smooth page transitions:

| Page | Description |
|---|---|
| 📊 Dashboard (Overview) | Balance card, quick actions, recent transactions |
| 💸 Send Money (Bank Transfer) | IFSC-based transfer with bank name lookup |
| 📷 Scan & Pay (QR) | Camera QR scanner + mobile number payment |
| 📜 Transactions | Full history with filter chips (All / Success / Failed / Fraud) |
| 📈 Analytics | Donut chart, trend line, average payment, fraud rate |
| 🛡️ Security Settings | Freeze, fraud thresholds, Change UPI PIN card |
| ⚙️ Profile Settings | Update name, email, sync balance |
| 💬 SMS Alerts | Notification inbox with fraud badges |

---

## 📦 Dependencies

=======
### Brute-Force Protection
All PIN entry points (login, payment, PIN change) share the same lockout system:
|
 Event 
|
 Limit 
|
 Lockout Duration 
|
|
---
|
---
|
---
|
|
 Wrong login PIN 
|
 3 attempts 
|
 5 minutes 
|
|
 Wrong payment PIN 
|
 3 attempts 
|
 5 minutes 
|
|
 Wrong PIN change attempt 
|
 3 attempts 
|
 5 minutes 
|
---
## 💳 API Reference
### Authentication & Users
|
 Method 
|
 Endpoint 
|
 Description 
|
|
---
|
---
|
---
|
|
`POST`
|
`/api/register`
|
 Register a new bank account 
|
|
`POST`
|
`/api/login`
|
 Authenticate with account number + PIN 
|
|
`GET`
|
`/api/user/<account>`
|
 Get user profile 
|
|
`POST`
|
`/api/freeze`
|
 Toggle emergency account freeze 
|
|
`POST`
|
`/api/user/<account>/change-pin`
|
 Change UPI/payment PIN securely 
|
|
`PATCH`
|
`/api/user/<account>/balance`
|
 Sync real bank balance 
|
### Transactions
|
 Method 
|
 Endpoint 
|
 Description 
|
|
---
|
---
|
---
|
|
`POST`
|
`/api/transaction`
|
 Submit a new transaction 
|
|
`GET`
|
`/api/transactions/<account>`
|
 Get transaction history 
|
|
`GET`
|
`/api/transaction/<tx_id>`
|
 Get single transaction 
|
|
`GET`
|
`/api/stats/<account>`
|
 Get analytics / spending stats 
|
### Payments
|
 Method 
|
 Endpoint 
|
 Description 
|
|
---
|
---
|
---
|
|
`POST`
|
`/api/pay/qr`
|
 QR / mobile UPI payment 
|
|
`POST`
|
`/api/pay/mobile`
|
 Send money to mobile number 
|
|
`POST`
|
`/api/pay/bills`
|
 Pay utility / recharge bills 
|
|
`POST`
|
`/api/pay/bank-transfer`
|
 Transfer via IFSC (NEFT/IMPS) 
|
### Utilities
|
 Method 
|
 Endpoint 
|
 Description 
|
|
---
|
---
|
---
|
|
`POST`
|
`/api/simulate`
|
 Simulate a random transaction 
|
|
`POST`
|
`/api/simulate/burst`
|
 Fire 5 rapid transactions (stress test) 
|
|
`GET`
|
`/api/notifications/<account>`
|
 SMS alert inbox 
|
|
`POST`
|
`/api/undo/<tx_id>`
|
 Undo / cancel within 10-second window 
|
---
## 🧠 Fraud Detection Engine
The `FraudDetector` service analyzes each transaction in real time using multiple rules:
|
 Rule 
|
 Description 
|
|
---
|
---
|
|
**
High Amount
**
|
 Flags transfers above the configured threshold (default: ₹50,000) 
|
|
**
Rapid Transactions
**
|
 Flags >3 transactions within 60 seconds 
|
|
**
Unknown Receiver
**
|
 Flags large amounts sent to new/unrecognized receivers 
|
|
**
Odd Hours
**
|
 Flags transactions between 12 AM – 4 AM 
|
|
**
Round Amount
**
|
 Flags suspicious round-figure amounts 
|
Each transaction receives a **risk score (0–100)** and a **risk level** (low / medium / high / critical).
---
## 📡 Real-Time Features (WebSocket)
The dashboard maintains a live Socket.IO connection for:
|
 Event 
|
 Payload 
|
|
---
|
---
|
|
`new_transaction`
|
 Full transaction details + fraud flags + balance 
|
|
`balance_update`
|
 Updated account balance 
|
|
`monitor_status`
|
 Auto-monitor toggle changes 
|
|
`transaction_finalized`
|
 PENDING → SUCCESS after undo window expires 
|
---
## 🎨 UI Pages
The frontend is a **Single Page Application** (SPA) with smooth page transitions:
|
 Page 
|
 Description 
|
|
---
|
---
|
|
 📊 Dashboard (Overview) 
|
 Balance card, quick actions, recent transactions 
|
|
 💸 Send Money (Bank Transfer) 
|
 IFSC-based transfer with bank name lookup 
|
|
 📷 Scan & Pay (QR) 
|
 Camera QR scanner + mobile number payment 
|
|
 📜 Transactions 
|
 Full history with filter chips (All / Success / Failed / Fraud) 
|
|
 📈 Analytics 
|
 Donut chart, trend line, average payment, fraud rate 
|
|
 🛡️ Security Settings 
|
 Freeze, fraud thresholds, Change UPI PIN card 
|
|
 ⚙️ Profile Settings 
|
 Update name, email, sync balance 
|
|
 💬 SMS Alerts 
|
 Notification inbox with fraud badges 
|
---
## 📦 Dependencies
>>>>>>> 2ffe5ee639ad582267ad8c7874f59b7e0563e5bd
```
flask
flask-socketio
pymongo
python-dotenv
eventlet
```
<<<<<<< HEAD

Full list in [`requirements.txt`](requirements.txt).

---

## 🛡️ License

This project is licensed under the **MIT License** — free to use, modify, and distribute.

---

## 👨‍💻 Author

**Harinath S**
- 🎓 B.Tech Computer Science
- 💼 Full-Stack Developer & Fintech Enthusiast

---

> ⭐ *Star this repo if you found it useful!*
>
> *Built with ❤️ using Flask, MongoDB, and Socket.IO*
=======
Full list in [`requirements.txt`](requirements.txt).
---
## 🛡️ License
This project is licensed under the **MIT License** — free to use, modify, and distribute.
---
## 👨‍💻 Author
**Harinath S**
- 🎓 B.Tech Computer Science
- 💼 Full-Stack Developer & Fintech Enthusiast
---
> ⭐ *Star this repo if you found it useful!*
>
> *Built with ❤️ using Flask, MongoDB, and Socket.IO*
# 💎 BankMonitor — Real-Time Payment Monitoring & UPI Dashboard
![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3.x-000000?style=for-the-badge&logo=flask&logoColor=white)
![MongoDB](https://img.shields.io/badge/MongoDB-6.x-47A248?style=for-the-badge&logo=mongodb&logoColor=white)
![Socket.IO](https://img.shields.io/badge/Socket.IO-4.7-010101?style=for-the-badge&logo=socketdotio&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow?style=for-the-badge)
> **A premium, real-time banking dashboard** with fraud detection, UPI payments, SMS alerts, and a secure Google Pay-style PIN change flow — all built on Python Flask + MongoDB.
---
## 📸 Features at a Glance
|
 Feature 
|
 Description 
|
|
---
|
---
|
|
 🏦 
**
Real-Time Balance Sync
**
|
 Paste any bank SMS to instantly sync your exact live balance 
|
|
 💸 
**
UPI / QR Pay
**
|
 Scan QR codes or enter mobile numbers to send money instantly 
|
|
 📱 
**
Send to Mobile
**
|
 Transfer money to any 10-digit mobile number via UPI 
|
|
 📑 
**
Bill Payments
**
|
 Pay electricity, water, gas, broadband, DTH, recharge & more 
|
|
 🏛️ 
**
Bank Transfer
**
|
 NEFT/IMPS transfers via IFSC code with real bank name lookup 
|
|
 🚨 
**
Fraud Detection
**
|
 Real-time AI-powered fraud scoring with instant SMS alerts 
|
|
 🧊 
**
Emergency Freeze
**
|
 One-click account freeze blocks ALL outgoing payments instantly 
|
|
 🔐 
**
Secure UPI PIN
**
|
 Google Pay-style 3-step PIN change with SHA-256 encryption 
|
|
 📊 
**
Analytics Dashboard
**
|
 Donut charts, trend lines, payment type breakdowns 
|
|
 ↩️ 
**
Undo Window
**
|
 10-second undo window on every payment (PENDING → SUCCESS) 
|
|
 🔔 
**
SMS Inbox
**
|
 Live notification inbox for all transaction alerts 
|
|
 👤 
**
Session Security
**
|
 Auto-logout after 2-minute inactivity + brute-force lockout 
|
---
## 🏗️ Project Structure
```
Bank montoring/
├── app.py                    # Flask application entry point + SocketIO setup
├── config.py                 # Environment config (MongoDB URI, secrets)
├── db_shim.py                # MongoDB connection helper / shim layer
├── requirements.txt          # Python dependencies
├── .env.example              # Example environment variables
│
├── models/
│   ├── user.py               # User document schema & helpers
│   └── transaction.py        # Transaction document schema & helpers
│
├── routes/
│   ├── user_routes.py        # Register, login, profile, freeze, PIN change
│   ├── transaction_routes.py # Add transaction, history, QR pay, simulations
│   ├── payment_routes.py     # Mobile pay, bill pay, bank transfer
│   ├── webhook_routes.py     # SMS webhook receiver for auto balance sync
│   └── undo_routes.py        # Transaction undo / cancellation logic
│
├── services/
│   ├── fraud_detection.py    # Rule-based fraud scoring engine
│   ├── notification.py       # SMS alert dispatcher
│   └── bank_feed.py          # Real balance fetch / bank API simulation
│
├── templates/
│   ├── index.html            # Landing page (registration + login)
│   └── dashboard.html        # Main SPA dashboard (all pages)
│
└── static/
    ├── css/style.css         # Full design system (dark fintech theme)
    └── js/dashboard.js       # All frontend logic (SPA, WebSocket, charts)
```
---
## 🚀 Quick Start
### Prerequisites
- Python 3.10+
- MongoDB (local or Atlas)
- `pip` package manager
### Installation
```bash
# 1. Clone the repository
git clone https://github.com/your-username/bankmonitor.git
cd bankmonitor
# 2. Create and activate a virtual environment
python -m venv venv
venv\Scripts\activate          # Windows
# source venv/bin/activate     # macOS/Linux
# 3. Install dependencies
pip install -r requirements.txt
# 4. Configure environment variables
copy .env.example .env
# Edit .env with your MongoDB URI and secret key
# 5. Start the server
python app.py
```
Visit **http://localhost:5000** to open the dashboard.
---
## ⚙️ Environment Variables
Create a `.env` file based on `.env.example`:
```env
MONGO_URI=mongodb://localhost:27017/bankmonitor
SECRET_KEY=your-super-secret-key-here
FLASK_ENV=development
SMS_API_KEY=optional_sms_api_key
```
---
## 🔐 Security Architecture
### UPI PIN System
```
User Input (4-digit PIN)
        │
        ▼
   SHA-256 Hash
        │
        ▼
  Stored in MongoDB  ←──── All payments verify against hash
```
- **Step 1** — User enters current PIN (verified against stored SHA-256 hash)
- **Step 2** — User sets new PIN
- **Step 3** — User confirms new PIN
- **Success** — New PIN hashed with SHA-256 and stored securely
### Brute-Force Protection
All PIN entry points (login, payment, PIN change) share the same lockout system:
|
 Event 
|
 Limit 
|
 Lockout Duration 
|
|
---
|
---
|
---
|
|
 Wrong login PIN 
|
 3 attempts 
|
 5 minutes 
|
|
 Wrong payment PIN 
|
 3 attempts 
|
 5 minutes 
|
|
 Wrong PIN change attempt 
|
 3 attempts 
|
 5 minutes 
|
---
## 💳 API Reference
### Authentication & Users
|
 Method 
|
 Endpoint 
|
 Description 
|
|
---
|
---
|
---
|
|
`POST`
|
`/api/register`
|
 Register a new bank account 
|
|
`POST`
|
`/api/login`
|
 Authenticate with account number + PIN 
|
|
`GET`
|
`/api/user/<account>`
|
 Get user profile 
|
|
`POST`
|
`/api/freeze`
|
 Toggle emergency account freeze 
|
|
`POST`
|
`/api/user/<account>/change-pin`
|
 Change UPI/payment PIN securely 
|
|
`PATCH`
|
`/api/user/<account>/balance`
|
 Sync real bank balance 
|
### Transactions
|
 Method 
|
 Endpoint 
|
 Description 
|
|
---
|
---
|
---
|
|
`POST`
|
`/api/transaction`
|
 Submit a new transaction 
|
|
`GET`
|
`/api/transactions/<account>`
|
 Get transaction history 
|
|
`GET`
|
`/api/transaction/<tx_id>`
|
 Get single transaction 
|
|
`GET`
|
`/api/stats/<account>`
|
 Get analytics / spending stats 
|
### Payments
|
 Method 
|
 Endpoint 
|
 Description 
|
|
---
|
---
|
---
|
|
`POST`
|
`/api/pay/qr`
|
 QR / mobile UPI payment 
|
|
`POST`
|
`/api/pay/mobile`
|
 Send money to mobile number 
|
|
`POST`
|
`/api/pay/bills`
|
 Pay utility / recharge bills 
|
|
`POST`
|
`/api/pay/bank-transfer`
|
 Transfer via IFSC (NEFT/IMPS) 
|
### Utilities
|
 Method 
|
 Endpoint 
|
 Description 
|
|
---
|
---
|
---
|
|
`POST`
|
`/api/simulate`
|
 Simulate a random transaction 
|
|
`POST`
|
`/api/simulate/burst`
|
 Fire 5 rapid transactions (stress test) 
|
|
`GET`
|
`/api/notifications/<account>`
|
 SMS alert inbox 
|
|
`POST`
|
`/api/undo/<tx_id>`
|
 Undo / cancel within 10-second window 
|
---
## 🧠 Fraud Detection Engine
The `FraudDetector` service analyzes each transaction in real time using multiple rules:
|
 Rule 
|
 Description 
|
|
---
|
---
|
|
**
High Amount
**
|
 Flags transfers above the configured threshold (default: ₹50,000) 
|
|
**
Rapid Transactions
**
|
 Flags >3 transactions within 60 seconds 
|
|
**
Unknown Receiver
**
|
 Flags large amounts sent to new/unrecognized receivers 
|
|
**
Odd Hours
**
|
 Flags transactions between 12 AM – 4 AM 
|
|
**
Round Amount
**
|
 Flags suspicious round-figure amounts 
|
Each transaction receives a **risk score (0–100)** and a **risk level** (low / medium / high / critical).
---
## 📡 Real-Time Features (WebSocket)
The dashboard maintains a live Socket.IO connection for:
|
 Event 
|
 Payload 
|
|
---
|
---
|
|
`new_transaction`
|
 Full transaction details + fraud flags + balance 
|
|
`balance_update`
|
 Updated account balance 
|
|
`monitor_status`
|
 Auto-monitor toggle changes 
|
|
`transaction_finalized`
|
 PENDING → SUCCESS after undo window expires 
|
---
## 🎨 UI Pages
The frontend is a **Single Page Application** (SPA) with smooth page transitions:
|
 Page 
|
 Route / Nav 
|
|
---
|
---
|
|
 📊 Dashboard (Overview) 
|
 Default landing 
|
|
 💸 Send Money (Bank Transfer) 
|
 IFSC-based transfer 
|
|
 📷 Scan & Pay (QR) 
|
 Camera QR scanner + mobile pay 
|
|
 📜 Transactions 
|
 Full history with filters & search 
|
|
 📈 Analytics 
|
 Donut chart, trend line, fraud rate 
|
|
 🛡️ Security Settings 
|
 Freeze, fraud thresholds, Change UPI PIN 
|
|
 ⚙️ Profile Settings 
|
 Update name, email, avatar 
|
|
 💬 SMS Alerts 
|
 Notification inbox 
|
---
## 📦 Dependencies
```
flask
flask-socketio
pymongo
python-dotenv
eventlet
hashlib (stdlib)
```
Full list in [`requirements.txt`](requirements.txt).
---
## 🛡️ License
This project is licensed under the **MIT License** — free to use, modify, and distribute.
---
## 👨‍💻 Author
**Harinath S**
- 🎓 B.Tech Computer Science
- 💼 Full-Stack Developer & Fintech Enthusiast
---
## ⭐ Star this repo if you found it useful!
> *Built with ❤️ using Flask, MongoDB, and Socket.IO*
>>>>>>> 2ffe5ee639ad582267ad8c7874f59b7e0563e5bd
