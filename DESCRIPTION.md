## 💎 BankMonitor — Project Description

---

### Short Description (1 line — for GitHub "About")

> Real-time UPI payment monitoring dashboard with fraud detection, SMS alerts, QR pay, bill payments, and a secure Google Pay-style PIN system — built with Flask, MongoDB & Socket.IO.

---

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
