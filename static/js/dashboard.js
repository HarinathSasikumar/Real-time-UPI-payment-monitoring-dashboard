/* ════════════════════════════════════════════════════════════════════════════
   Dashboard JavaScript v2 — Real-Time Payment Monitoring System
   ════════════════════════════════════════════════════════════════════════════ */
'use strict';

// ── State ──────────────────────────────────────────────────────────────────
let accountNumber        = '';
let allTransactions      = [];
let filteredTransactions = [];
let currentFilter        = 'ALL';
let isFrozen             = false;
let isAutoMonitor        = false;
let socket               = null;
let smsUnreadCount       = 0;
let balancePollTimer     = null;   // periodic balance sync
let liveStatusTimer      = null;   // live-detect page poller

// QR Pay state
const qrPayState = {
  receiverName:   '',
  receiverMobile: '',
  receiverUpi:    '',
  isKnown:        false,
  amount:         0,
  pinBuffer:      '',
  pinAttempts:    0,
  cameraStream:   null,
  scanLoop:       null,
  currentBalance: 0,
};

// Donut chart colors per payment type
const PTYPE_COLORS = {
  UPI:         '#06b6d4',
  CARD:        '#8b5cf6',
  NET_BANKING: '#3b82f6',
  IMPS:        '#10b981',
  NEFT:        '#f59e0b',
  RTGS:        '#ef4444',
  WALLET:      '#ec4899',
};

// ── Init ───────────────────────────────────────────────────────────────────
// ── Constants ──────────────────────────────────────────────────────────────
const IDLE_TIMEOUT_SEC = 120; // 2-minute inactivity timeout

// ── Init ───────────────────────────────────────────────────────────────────
window.addEventListener('DOMContentLoaded', () => {
  const params  = new URLSearchParams(window.location.search);
  const urlAcct = params.get('account') || '';
  const stored  = localStorage.getItem('monitored_account') || '';

  // 1. App Protection — redirect to login if no "session"
  if (!urlAcct || urlAcct !== stored) {
    showToast('Secure Login', 'Session expired or unauthorized access. Redirecting…', 'error');
    setTimeout(() => window.location.href = '/', 1500);
    return;
  }

  accountNumber = urlAcct;
  updateWelcomeMessage();
  initSocketIO();
  loadUserProfile();
  loadStats();
  loadTransactions();
  loadAlerts();
  loadNotifications();
  startBalancePoll();        // safety-net poll every 8 s (WebSocket is primary)
  
  // 2. Start Inactivity Monitor
  initInactivityWatcher();

  // 3. Step 4→5: Fade out transition overlay → trigger dashboard entrance animations
  const overlay = document.getElementById('transitionOverlay');
  if (overlay) {
    // Tiny delay to ensure browser paints before removing active
    setTimeout(() => {
      overlay.classList.remove('active');
      // After all stagger animations finish (~1.1s), remove entering class
      // so hover states & interactions work normally
      setTimeout(() => {
        document.body.classList.remove('dashboard-entering');
      }, 1200);
    }, 60);
  }
});


function updateWelcomeMessage() {
  const hour = new Date().getHours();
  let greeting = 'Good Morning';
  if (hour >= 12 && hour < 17) greeting = 'Good Afternoon';
  if (hour >= 17) greeting = 'Good Evening';
  const el = document.getElementById('welcomeMsg');
  if (el) el.textContent = `${greeting}, User`;
}

// ── Inactivity Monitor ──────────────────────────────────────────────────────
let idleTime = 0;
function initInactivityWatcher() {
  const events = ['mousedown', 'mousemove', 'keypress', 'scroll', 'touchstart'];
  events.forEach(e => document.addEventListener(e, resetIdleTimer, true));
  
  // Increment counter every second
  setInterval(() => {
    idleTime++;
    if (idleTime >= IDLE_TIMEOUT_SEC) {
      handleSessionExpire();
    }
  }, 1000);
}

function resetIdleTimer() {
  idleTime = 0;
}

function handleSessionExpire() {
  localStorage.removeItem('monitored_account');
  localStorage.removeItem('session_start');
  window.location.href = '/?expired=1';
}


// ── Socket.IO ──────────────────────────────────────────────────────────────
function initSocketIO() {
  socket = io({ transports: ['websocket', 'polling'] });

  socket.on('connect', () => {
    console.log('WebSocket connected:', socket.id);
    socket.emit('watch_account', { account_number: accountNumber });
  });

  socket.on('disconnect', () => {
    showToast('Connection Lost', 'WebSocket disconnected. Reconnecting…', 'error');
  });

  socket.on('new_transaction', (data) => {
    if (data.account_number !== accountNumber) return;

    const tx = data.transaction;
    showTransactionToast(tx, data.is_flagged, data.fraud_reasons || []);
    prependTransaction(tx);

    // Instantly reflect new balance — no extra fetch needed
    if (data.balance != null) _applyBalance(data.balance, true);

    loadStats();
    updateFraudBadge();
    loadLiveDetectFeed();     // refresh live-detect feed

    // Increment SMS unread count and refresh inbox
    smsUnreadCount++;
    updateBellBadge();
    loadNotifications();
  });

  // Auto-detected balance push (fired on every successful transaction + on watch_account)
  socket.on('balance_update', (data) => {
    if (data.account_number !== accountNumber) return;
    const isVerified = data.is_verified || data.source === 'bank_sms';
    _applyBalance(data.balance ?? 0, isVerified);
    _setBalanceSourceBadge(isVerified);
    
    // Sync freeze / auto-monitor state when pushed alongside balance
    if (data.auto_monitor !== undefined && data.auto_monitor !== isAutoMonitor) {
      isAutoMonitor = !!data.auto_monitor;
      updateAutoMonitorUI();
    }
    if (data.is_frozen !== undefined && data.is_frozen !== isFrozen) {
      isFrozen = !!data.is_frozen;
      updateFreezeUI();
    }
  });



  // Auto-monitor status change from server
  socket.on('monitor_status', (data) => {
    if (data.account_number !== accountNumber) return;
    isAutoMonitor = !!data.auto_monitor;
    updateAutoMonitorUI();
  });

  // Defer so socket is assigned
  setTimeout(_initPaymentSocketListeners, 500);
}

// ── User Profile ───────────────────────────────────────────────────────────
async function loadUserProfile() {
  try {
    const res  = await fetch(`/api/user/${encodeURIComponent(accountNumber)}`);
    if (!res.ok) {
      showToast('Error', 'User not found. Redirecting…', 'error');
      setTimeout(() => window.location.href = '/', 2500);
      return;
    }
    const user = await res.json();
    const uName = user.name || 'User';
    setText('userNameTop', uName);
    setText('userInitial', uName.charAt(0).toUpperCase());
    setText('sidebarName', uName);
    setText('sidebarAcctNum', user.masked_account || accountNumber);
    // New settings/profile fields
    const settingsName = document.getElementById('settingsName');
    if (settingsName) settingsName.textContent = user.name;
    const settingsAcct = document.getElementById('settingsAcct');
    if (settingsAcct) settingsAcct.textContent = 'Account: ' + (user.masked_account || accountNumber);
    const settingsInitial = document.getElementById('settingsInitial');
    if (settingsInitial) settingsInitial.textContent = user.name.charAt(0).toUpperCase();

    // Sidebar specifically
    const sidebarUpi = document.getElementById('sidebarUpi');
    if (sidebarUpi) sidebarUpi.textContent = 'UPI: ' + (user.upi_id || '—');
    const sidebarPhone = document.getElementById('sidebarPhone');
    if (sidebarPhone) sidebarPhone.textContent = '📞 ' + (user.phone_number || '—');

    // Balance
    const bal = user.balance ?? 0;
    const isVerified = !!user.is_verified_balance;
    _applyBalance(bal, isVerified);
    _setBalanceSourceBadge(isVerified);

    if (user.fraud_threshold_override) {
      const o = user.fraud_threshold_override;
      setInputIfVal('set_high_amount',  o.high_amount);
      setInputIfVal('set_rapid_window', o.rapid_tx_window);
      setInputIfVal('set_rapid_limit',  o.rapid_tx_limit);
      setInputIfVal('set_unknown_rcv',  o.unknown_receiver);
    }

    isFrozen      = !!user.is_frozen;
    isAutoMonitor = !!user.auto_monitor;
    updateFreezeUI();
    updateAutoMonitorUI();
    
    // Update security page rich status
    const richStatus = document.getElementById('freezeStatusRich');
    if (richStatus) {
      richStatus.className = isFrozen ? 'alert-box error mb-4' : 'alert-box info mb-4';
      richStatus.textContent = isFrozen 
        ? '🧊 Status: ACCOUNT FROZEN. All outgoing payments are blocked.' 
        : '🛡️ Status: Your account is currently active and secure.';
    }
  } catch (e) {
    console.error('loadUserProfile error', e);
  }
}

function setInputIfVal(id, val) {
  if (val !== null && val !== undefined) {
    const el = document.getElementById(id);
    if (el) el.value = val;
  }
}

// ── Stats ──────────────────────────────────────────────────────────────────
async function loadStats() {
  try {
    const res  = await fetch(`/api/stats/${encodeURIComponent(accountNumber)}`);
    if (!res.ok) return;
    const data = await res.json();

    setText('statTotal', data.total_transactions);
    setText('statSuccess', data.status_breakdown.SUCCESS.count);
    setText('statFailed', data.status_breakdown.FAILED.count);
    setText('statFlagged', data.flagged_transactions);

    const totalAmt = data.total_amount || 0;
    setText('statTotalAmount', '₹' + formatAmount(totalAmt));

    // Balance
    const bal = data.balance ?? 0;
    setText('statBalance', '₹' + formatAmount(bal));
    setText('sidebarBalance', '₹' + formatAmount(bal));

    // Bars
    const total = data.total_transactions || 1;
    const sc    = data.status_breakdown.SUCCESS.count;
    const fc    = data.status_breakdown.FAILED.count;
    const pc    = data.status_breakdown.PENDING.count;

    const elSuccess = document.getElementById('barSuccess');
    if (elSuccess) elSuccess.style.width = (sc / total * 100) + '%';
    const elFailed = document.getElementById('barFailed');
    if (elFailed) elFailed.style.width = (fc / total * 100) + '%';
    const elPending = document.getElementById('barPending');
    if (elPending) elPending.style.width = (pc / total * 100) + '%';
    
    setText('barSuccessCount', sc);
    setText('barFailedCount', fc);
    setText('barPendingCount', pc);

    setText('navFraudCount', data.flagged_transactions);

    isFrozen = !!data.is_frozen;
    updateFreezeUI();

    // Feed payment type breakdown into analytics
    if (data.payment_type_breakdown) {
      renderAnalytics(data, allTransactions);
    }
  } catch (e) {
    console.error('loadStats error', e);
  }
}

// ── Transactions ───────────────────────────────────────────────────────────
async function loadTransactions() {
  try {
    const res  = await fetch(`/api/transactions/${encodeURIComponent(accountNumber)}?per_page=200`);
    if (!res.ok) return;
    const data = await res.json();
    allTransactions      = data.transactions || [];
    filteredTransactions = applyFilter(allTransactions, currentFilter);
    renderTransactions(filteredTransactions);
    renderRecent(allTransactions.slice(0, 6));
    loadStats();   // also triggers analytics refresh
  } catch (e) {
    console.error('loadTransactions error', e);
  }
}

function applyFilter(txs, filter) {
  if (filter === 'ALL')     return txs;
  if (filter === 'FLAGGED') return txs.filter(t => t.is_flagged);
  return txs.filter(t => t.status === filter);
}

function filterTx(filter, btn) {
  currentFilter = filter;
  document.querySelectorAll('.filter-chip').forEach(c => c.classList.remove('active'));
  if (btn) btn.classList.add('active');
  const searchVal = document.getElementById('txSearch').value.toLowerCase();
  filteredTransactions = applyFilter(allTransactions, filter)
    .filter(t => !searchVal || t.receiver_name.toLowerCase().includes(searchVal));
  renderTransactions(filteredTransactions);
}

function searchTx(val) {
  const lower = val.toLowerCase();
  filteredTransactions = applyFilter(allTransactions, currentFilter)
    .filter(t => !lower ||
      t.receiver_name.toLowerCase().includes(lower) ||
      t.receiver_account.toLowerCase().includes(lower));
  renderTransactions(filteredTransactions);
}

function renderTransactions(txs) {
  const wrap = document.getElementById('txListWrap');
  if (!txs || txs.length === 0) {
    wrap.innerHTML = `<div class="empty-state"><div class="big-icon">💳</div>No transactions found.</div>`;
    return;
  }
  wrap.innerHTML = txs.map(tx => buildTxCard(tx)).join('');
}

function renderRecent(txs) {
  const wrap = document.getElementById('recentList');
  if (!txs || txs.length === 0) {
    wrap.innerHTML = `<div class="empty-state" style="padding:1.5rem 0;"><div class="big-icon">📭</div>No activity yet.</div>`;
    return;
  }
  wrap.innerHTML = txs.map(tx => buildTxCard(tx, true)).join('');
}

function buildTxCard(tx, compact = false) {
  const isDebit  = tx.status === 'SUCCESS' || tx.status === 'PENDING'; // assuming all monitored are outflows for now
  const amountCls = isDebit ? 'debit' : 'credit';
  const prefix    = isDebit ? '-' : '+';
  const statusCls = tx.status === 'SUCCESS' ? 'status-success' : 'status-failed';
  const amount    = prefix + '₹' + formatAmount(tx.amount);
  const time      = formatTime(tx.timestamp);
  const initial   = tx.receiver_name.charAt(0).toUpperCase();

  return `
    <div class="tx-item" title="${esc(tx.transaction_id)}">
      <div class="tx-info">
        <div class="tx-avatar">${initial}</div>
        <div>
          <div class="tx-name">${esc(tx.receiver_name)}</div>
          <div class="tx-time">${time} • ${tx.payment_type}</div>
        </div>
      </div>
      <div style="text-align: right;">
        <div class="tx-amount ${amountCls}">${amount}</div>
        <span class="tx-status ${statusCls}">${tx.status}</span>
      </div>
    </div>`;
}

function prependTransaction(tx) {
  allTransactions.unshift(tx);
  filteredTransactions = applyFilter(allTransactions, currentFilter);
  renderTransactions(filteredTransactions);
  renderRecent(allTransactions.slice(0, 6));
}

// ── Alerts Page ────────────────────────────────────────────────────────────
async function loadAlerts() {
  try {
    const res  = await fetch(`/api/transactions/${encodeURIComponent(accountNumber)}?per_page=200`);
    if (!res.ok) return;
    const data    = await res.json();
    const flagged = (data.transactions || []).filter(t => t.is_flagged);

    const wrap = document.getElementById('alertListWrap');
    if (flagged.length === 0) {
      wrap.innerHTML = `<div class="empty-state"><div class="big-icon">✅</div>No suspicious transactions detected.<br><span class="text-xs">Fraud detection is actively monitoring your account.</span></div>`;
      return;
    }
    wrap.innerHTML = flagged.map(tx => `
      <div class="card p-6" style="border-color:rgba(239,68,68,0.35);background:rgba(239,68,68,0.04);">
        <div style="display:flex;align-items:flex-start;justify-content:space-between;margin-bottom:.6rem;gap:1rem;">
          <div>
            <div style="font-weight:700;font-size:1rem;">⚠️ ${esc(tx.receiver_name)}</div>
            <div class="text-sm text-sec mt-1">₹${formatAmount(tx.amount)} via ${tx.payment_type} · ${formatTime(tx.timestamp)}</div>
          </div>
          <span class="badge badge-flagged" style="flex-shrink:0;">🚨 Flagged</span>
        </div>
        <div class="fraud-reasons">${(tx.fraud_reasons||[]).map(r=>`⚠️ ${esc(r)}`).join('<br>')}</div>
        <div class="flex gap-3 mt-3">
          <div class="text-xs text-muted">TX ID: <code style="font-size:.72rem;">${esc(tx.transaction_id)}</code></div>
          <div class="text-xs text-muted">Channel: ${esc(tx.channel||'—')}</div>
          <div class="text-xs text-muted">Location: ${esc(tx.location||'—')}</div>
        </div>
      </div>`).join('');
  } catch (e) {
    console.error('loadAlerts error', e);
  }
}

function updateFraudBadge() {
  if (typeof allTransactions === 'undefined') return;
  const flagged = allTransactions.filter(t => t.is_flagged).length;
  const el = document.getElementById('navFraudCount');
  if (el) el.textContent = flagged;
}

// ── SMS Notifications ──────────────────────────────────────────────────────
async function loadNotifications() {
  try {
    const res  = await fetch(`/api/notifications/${encodeURIComponent(accountNumber)}?per_page=50`);
    if (!res.ok) return;
    const data  = await res.json();
    const notifs = data.notifications || [];

    // Update badge
    const count  = notifs.length;
    const el     = document.getElementById('navSmsCount');
    const bell   = document.getElementById('bellCount');
    if (el) {
      el.textContent = count;
      el.classList.toggle('hidden', count === 0);
    }
    if (bell) {
      const uCount = (typeof smsUnreadCount !== 'undefined') ? smsUnreadCount : 0;
      bell.textContent = uCount > 0 ? uCount : '';
      bell.classList.toggle('hidden', uCount === 0);
    }

    const wrap = document.getElementById('smsList');
    if (!wrap) return;
    if (notifs.length === 0) {
      wrap.innerHTML = `<div class="empty-state"><div class="big-icon">💬</div>No SMS alerts yet.<br><span class="text-xs">Alerts appear here whenever a transaction is processed.</span></div>`;
      return;
    }
    wrap.innerHTML = notifs.map(n => `
      <div class="sms-bubble ${n.is_fraudulent ? 'fraud' : ''}">
        <div class="sms-header">
          <span class="sms-from">${n.is_fraudulent ? '⚠️' : '✅'} BankMonitor SMS</span>
          <span class="sms-time">${formatTime(n.timestamp)}</span>
        </div>
        <div class="sms-body">${esc(n.message)}</div>
        <div class="sms-phone">→ ${esc(n.phone_number)}</div>
      </div>`).join('');
  } catch (e) {
    console.error('loadNotifications error', e);
  }
}

function updateBellBadge() {
  const bell = document.getElementById('bellCount');
  bell.textContent = smsUnreadCount;
  bell.classList.toggle('hidden', smsUnreadCount === 0);
}

// ── Analytics ──────────────────────────────────────────────────────────────
function renderAnalytics(statsData, txs) {
  // Mini stats
  if (txs && txs.length > 0) {
    const amounts = txs.map(t => t.amount);
    const avg = amounts.reduce((a,b)=>a+b,0) / amounts.length;
    const max = Math.max(...amounts);
    const min = Math.min(...amounts);
    const total    = txs.length;
    const flagged  = txs.filter(t=>t.is_flagged).length;
    const fRate    = total > 0 ? (flagged/total*100).toFixed(1) : '0.0';

    setText('analyticsAvg',       '₹' + formatAmount(avg));
    setText('analyticsMax',       '₹' + formatAmount(max));
    setText('analyticsMin',       '₹' + formatAmount(min));
    setText('analyticsFraudRate', fRate + '%');
  }

  // Payment type donut + bar
  const ptypes = statsData.payment_type_breakdown || [];
  if (ptypes.length > 0) {
    renderDonut(ptypes);
    renderPtypeBar(ptypes);
  }

  // Line chart
  renderLineChart(txs || []);

  // Update new fintech dashboard Spending Overview card
  const totalSpends = txs.reduce((sum, t) => sum + (t.status === 'SUCCESS' ? t.amount : 0), 0);
  const totalSpendsEl = document.querySelector('.chart-box div div div:first-child');
  if (totalSpendsEl) totalSpendsEl.textContent = '₹' + formatAmount(totalSpends);
}

function renderDonut(ptypes) {
  const canvas = document.getElementById('donutChart');
  if (!canvas) return;
  const ctx    = canvas.getContext('2d');
  const W = canvas.width, H = canvas.height;
  const cx = W/2, cy = H/2, R = 75, r = 45;

  ctx.clearRect(0, 0, W, H);

  const total = ptypes.reduce((s, p) => s + p.count, 0);
  let startAngle = 0;

  ptypes.forEach(p => {
    const slice = (p.count / total) * Math.PI * 2;
    const color = PTYPE_COLORS[p._id] || '#64748b';
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.arc(cx, cy, R, startAngle, startAngle + slice);
    ctx.closePath();
    ctx.fillStyle = color;
    ctx.fill();
    startAngle += slice;
  });

  // Center hole
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.fillStyle = getComputedStyle(document.body).getPropertyValue('--bg-card') || '#0a1428';
  ctx.fill();

  setText('donutCenterVal', total);

  // Legend
  const legend = document.getElementById('donutLegend');
  if (legend) {
    legend.innerHTML = ptypes.map(p => {
      const pct = ((p.count/total)*100).toFixed(1);
      const color = PTYPE_COLORS[p._id] || '#64748b';
      return `<div class="legend-item">
        <div class="legend-dot" style="background:${color};"></div>
        <span class="text-sm" style="flex:1;">${esc(p._id)}</span>
        <span class="text-sm text-muted">${p.count} (${pct}%)</span>
      </div>`;
    }).join('');
  }
}

function renderPtypeBar(ptypes) {
  const wrap = document.getElementById('ptypeBarChart');
  if (!wrap) return;
  const maxTotal = Math.max(...ptypes.map(p => p.total), 1);
  wrap.innerHTML = ptypes.map(p => {
    const color = PTYPE_COLORS[p._id] || '#64748b';
    const pct   = (p.total / maxTotal * 100).toFixed(1);
    return `<div class="bar-row">
      <div class="text-sm" style="color:${color};">${esc(p._id)}</div>
      <div class="mini-bar"><div class="mini-bar-fill" style="width:${pct}%;background:${color};"></div></div>
      <div class="text-sm text-right font-mono">₹${formatAmount(p.total)}</div>
    </div>`;
  }).join('');
}

function renderLineChart(txs) {
  const canvas = document.getElementById('lineChart');
  if (!canvas) return;
  const ctx  = canvas.getContext('2d');
  const last  = txs.slice(0,10).reverse();
  if (last.length < 2) { ctx.clearRect(0,0,canvas.width,canvas.height); return; }

  canvas.width = canvas.parentElement.clientWidth || 600;
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  const amounts = last.map(t=>t.amount);
  const maxA = Math.max(...amounts, 1);
  const minA = Math.min(...amounts, 0);
  const range = maxA - minA || 1;
  const pad = 20;

  const pts = last.map((t,i) => ({
    x: pad + (i / (last.length-1)) * (W - pad*2),
    y: H - pad - ((t.amount - minA) / range) * (H - pad*2),
    f: t.is_flagged,
  }));

  // Area fill
  const grad = ctx.createLinearGradient(0, 0, 0, H);
  grad.addColorStop(0,   'rgba(59,130,246,0.25)');
  grad.addColorStop(1,   'rgba(59,130,246,0)');
  ctx.beginPath();
  ctx.moveTo(pts[0].x, H - pad);
  pts.forEach(p => ctx.lineTo(p.x, p.y));
  ctx.lineTo(pts[pts.length-1].x, H - pad);
  ctx.closePath();
  ctx.fillStyle = grad;
  ctx.fill();

  // Line
  ctx.beginPath();
  ctx.strokeStyle = '#3b82f6';
  ctx.lineWidth   = 2;
  ctx.lineJoin    = 'round';
  pts.forEach((p,i) => i===0 ? ctx.moveTo(p.x,p.y) : ctx.lineTo(p.x,p.y));
  ctx.stroke();

  // Dots
  pts.forEach(p => {
    ctx.beginPath();
    ctx.arc(p.x, p.y, 4, 0, Math.PI*2);
    ctx.fillStyle   = p.f ? '#ef4444' : '#3b82f6';
    ctx.strokeStyle = p.f ? '#fca5a5' : '#93c5fd';
    ctx.lineWidth   = 2;
    ctx.fill();
    ctx.stroke();
  });
}

function setText(id, val) {
  const el = document.getElementById(id);
  if (el) el.textContent = val;
}

// ── Add Transaction form ───────────────────────────────────────────────────
document.getElementById('addTxForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const btn     = document.getElementById('addTxBtn');
  const spinner = document.getElementById('addTxSpinner');
  const btnTxt  = document.getElementById('addTxBtnTxt');
  const alertEl = document.getElementById('addTxAlert');

  btn.disabled = true;
  spinner.classList.remove('hidden');
  btnTxt.style.opacity = '.4';
  alertEl.style.display = 'none';

  const payload = {
    sender_account:   accountNumber,
    receiver_name:    document.getElementById('tx_receiver_name').value.trim(),
    receiver_account: document.getElementById('tx_receiver_account').value.trim(),
    amount:           parseFloat(document.getElementById('tx_amount').value),
    payment_type:     document.getElementById('tx_payment_type').value,
    status:           document.getElementById('tx_status').value,
    description:      document.getElementById('tx_description').value.trim(),
  };

  try {
    const res  = await fetch('/api/transaction', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify(payload),
    });
    const data = await res.json();

    if (res.ok) {
      alertEl.className = 'alert-box success';
      alertEl.textContent = `✅ Transaction submitted!${data.is_flagged ? ' ⚠️ Fraud detected.' : ''}${data.balance!=null ? ` New balance: ₹${formatAmount(data.balance)}` : ''}`;
      alertEl.style.display = 'block';
      renderLastResult(data);
      document.getElementById('addTxForm').reset();
      loadStats();
    } else {
      alertEl.className = 'alert-box error';
      alertEl.textContent = `❌ ${data.error || 'Submission failed.'}`;
      alertEl.style.display = 'block';
    }
  } catch (err) {
    alertEl.className = 'alert-box error';
    alertEl.textContent = '❌ Network error. Is the server running?';
    alertEl.style.display = 'block';
  } finally {
    btn.disabled = false;
    spinner.classList.add('hidden');
    btnTxt.style.opacity = '1';
  }
});

function renderLastResult(data) {
  const tx    = data.transaction;
  const wrap  = document.getElementById('lastTxResult');
  const content = document.getElementById('lastTxContent');
  wrap.classList.remove('hidden');
  content.innerHTML = `
    <div style="display:flex;gap:.75rem;flex-wrap:wrap;margin-bottom:1rem;">
      <span class="badge badge-${tx.status.toLowerCase()}">${tx.status}</span>
      ${data.is_flagged ? '<span class="badge badge-flagged">🚨 Fraud Flagged</span>' : ''}
    </div>
    <div class="grid-2" style="gap:.6rem;">
      <div class="text-sm"><span class="text-sec">Receiver: </span><strong>${esc(tx.receiver_name)}</strong></div>
      <div class="text-sm"><span class="text-sec">Account: </span><strong>${maskAcct(tx.receiver_account)}</strong></div>
      <div class="text-sm"><span class="text-sec">Amount: </span><strong class="text-red">₹${formatAmount(tx.amount)}</strong></div>
      <div class="text-sm"><span class="text-sec">Type: </span><strong>${tx.payment_type}</strong></div>
      <div class="text-sm"><span class="text-sec">Channel: </span><strong>${esc(tx.channel||'—')}</strong></div>
      <div class="text-sm"><span class="text-sec">Location: </span><strong>${esc(tx.location||'—')}</strong></div>
      ${data.balance!=null ? `<div class="text-sm"><span class="text-sec">New Balance: </span><strong class="text-green">₹${formatAmount(data.balance)}</strong></div>` : ''}
      <div class="text-sm" style="grid-column:1/-1;"><span class="text-sec">TX ID: </span><code style="font-size:.76rem;">${tx.transaction_id}</code></div>
    </div>
    ${data.fraud_reasons && data.fraud_reasons.length ? `<div class="fraud-reasons mt-2">${data.fraud_reasons.map(r=>`⚠️ ${esc(r)}`).join('<br>')}</div>` : ''}
  `;
}

// ── Simulate ───────────────────────────────────────────────────────────────
async function simulateTransaction() {
  try {
    showToast('Simulating…', 'Generating random transaction', 'info');
    const res  = await fetch('/api/simulate', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ account_number: accountNumber }),
    });
    const data = await res.json();
    if (res.ok) {
      showTransactionToast(data.transaction, data.is_flagged, data.transaction.fraud_reasons || []);
    } else {
      showToast('Error', data.error || 'Simulation failed', 'error');
    }
  } catch (e) {
    showToast('Error', 'Network error during simulation', 'error');
  }
}

async function simulateBurst() {
  showToast('Burst Mode', 'Firing 5 rapid transactions…', 'info');
  try {
    const res  = await fetch('/api/simulate/burst', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ account_number: accountNumber, count: 5 }),
    });
    const data = await res.json();
    if (res.ok) {
      const flagged = data.results.filter(r=>r.is_flagged).length;
      showToast(
        '⚡ Burst Complete',
        `${data.results.length} transactions · ${flagged} flagged`,
        flagged > 0 ? 'fraud' : 'success'
      );
      loadStats();
      loadTransactions();
    } else {
      showToast('Error', data.error || 'Burst failed', 'error');
    }
  } catch (e) {
    showToast('Error', 'Network error', 'error');
  }
}

// ── Freeze ─────────────────────────────────────────────────────────────────
async function toggleFreeze() {
  const newState = !isFrozen;
  try {
    const res  = await fetch('/api/freeze', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ account_number: accountNumber, freeze: newState }),
    });
    const data = await res.json();
    if (res.ok) {
      isFrozen = newState;
      updateFreezeUI();
      showToast(
        newState ? '🧊 Account Frozen' : '🔓 Account Unfrozen',
        data.message,
        newState ? 'error' : 'success'
      );
    } else {
      showToast('Error', data.error || 'Operation failed', 'error');
    }
  } catch (e) {
    showToast('Error', 'Network error', 'error');
  }
}

function updateFreezeUI() {
  const fb  = document.getElementById('freezeBtn');
  const ub  = document.getElementById('unfreezeBtn');
  const fb2 = document.getElementById('freezeBtn2');
  const ub2 = document.getElementById('unfreezeBtn2');
  const tb  = document.getElementById('freezeTopBadge');
  const bar = document.getElementById('frozenWarningBar');

  if (fb)  fb.classList.toggle('hidden',  isFrozen);
  if (ub)  ub.classList.toggle('hidden', !isFrozen);
  if (fb2) fb2.classList.toggle('hidden', isFrozen);
  if (ub2) ub2.classList.toggle('hidden', !isFrozen);
  if (tb)  tb.classList.toggle('hidden', !isFrozen);
  if (bar) bar.classList.toggle('hidden', !isFrozen);
}

function updateAutoMonitorUI() {
  const tog  = document.getElementById('autoMonitorToggle');
  const lbl  = document.getElementById('autoMonitorToggleLabel');
  const stat = document.getElementById('autoMonitorStatus');
  if (tog)  tog.classList.toggle('on', isAutoMonitor);
  if (lbl)  lbl.textContent = isAutoMonitor ? 'Active' : 'Enable';
  if (stat) {
    stat.className = isAutoMonitor ? 'text-green text-xs fw-800' : 'text-muted text-xs';
    stat.textContent = isAutoMonitor ? '● MONITORING' : '○ ASLEEP';
  }
}

// ── Security Settings ──────────────────────────────────────────────────────
async function saveSecuritySettings() {
  const payload = {};
  const fields = [
    ['set_high_amount',  'high_amount'],
    ['set_rapid_window', 'rapid_tx_window'],
    ['set_rapid_limit',  'rapid_tx_limit'],
    ['set_unknown_rcv',  'unknown_receiver'],
  ];
  fields.forEach(([elId, key]) => {
    const val = document.getElementById(elId).value;
    payload[key] = val === '' ? null : parseFloat(val);
  });

  const alertEl = document.getElementById('settingsAlert');
  try {
    const res  = await fetch(`/api/user/${encodeURIComponent(accountNumber)}/settings`, {
      method:  'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify(payload),
    });
    const data = await res.json();
    if (res.ok) {
      alertEl.className = 'alert-box success';
      alertEl.textContent = '✅ Security settings updated successfully.';
      showToast('Settings Saved', 'Fraud thresholds have been updated.', 'success');
    } else {
      alertEl.className = 'alert-box error';
      alertEl.textContent = `❌ ${data.error || 'Save failed.'}`;
    }
    alertEl.style.display = 'block';
  } catch (e) {
    alertEl.className = 'alert-box error';
    alertEl.textContent = '❌ Network error.';
    alertEl.style.display = 'block';
  }
}

async function loadSecuritySettings() {
  await loadUserProfile();
  showToast('Loaded', 'Current security settings loaded.', 'success');
}

// ── Sync Real Account Balance ──────────────────────────────────────────────
async function syncRealBalance() {
  const alertEl  = document.getElementById('syncBalanceAlert');
  const btn      = document.getElementById('syncBalanceBtn');
  const spinner  = document.getElementById('syncBalanceSpinner');
  const btnTxt   = document.getElementById('syncBalanceBtnTxt');
  const inputEl  = document.getElementById('syncBalanceInput');

  const val = parseFloat(inputEl.value);
  if (isNaN(val) || val < 0) {
    alertEl.className = 'alert-box error';
    alertEl.textContent = '❌ Please enter a valid non-negative balance amount.';
    alertEl.style.display = 'block';
    return;
  }

  btn.disabled = true;
  spinner.classList.remove('hidden');
  btnTxt.style.opacity = '.4';
  alertEl.style.display = 'none';

  try {
    const res  = await fetch(`/api/user/${encodeURIComponent(accountNumber)}/balance`, {
      method:  'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ balance: val }),
    });
    const data = await res.json();
    if (res.ok) {
      alertEl.className = 'alert-box success';
      alertEl.textContent = `✅ Balance synced to ₹${formatAmount(val)}. Dashboard updated.`;
      alertEl.style.display = 'block';
      _applyBalance(val, true);   // instantly flash all balance widgets
      inputEl.value = '';
      showToast('🏦 Balance Synced', `Your actual balance ₹${formatAmount(val)} is now active.`, 'success');
    } else {
      alertEl.className = 'alert-box error';
      alertEl.textContent = `❌ ${data.error || 'Sync failed.'}`;
      alertEl.style.display = 'block';
    }
  } catch (e) {
    alertEl.className = 'alert-box error';
    alertEl.textContent = '❌ Network error.';
    alertEl.style.display = 'block';
  } finally {
    btn.disabled = false;
    spinner.classList.add('hidden');
    btnTxt.style.opacity = '1';
  }
}

// ── Balance source badge ─────────────────────────────────────────────────────
// Shows '✅ Synced from Bank SMS' when balance is real, else shows warning
function _setBalanceSourceBadge(fromBank) {
  const yes = document.getElementById('balSourceBadge');
  const est = document.getElementById('balEstBadge');
  if (yes) yes.style.display = fromBank ? 'block' : 'none';
  if (est) est.style.display = fromBank ? 'none'  : 'block';
}

// ── Quick SMS Balance Sync (Overview page card) ──────────────────────────────
async function quickSmsSync() {
  const alertEl = document.getElementById('quickSmsAlert');
  const btn     = document.getElementById('quickSmsSyncBtn');
  const spinner = document.getElementById('quickSmsSpinner');
  const btnTxt  = document.getElementById('quickSmsBtnTxt');
  const inputEl = document.getElementById('quickSmsInput');
  const smsText = (inputEl?.value || '').trim();

  if (!smsText) {
    alertEl.className = 'alert-box error';
    alertEl.textContent = '❌ Please paste your bank SMS first.';
    alertEl.style.display = 'block';
    return;
  }

  btn.disabled = true;
  spinner.classList.remove('hidden');
  btnTxt.style.opacity = '.4';
  alertEl.style.display = 'none';

  try {
    // First try the balance-sync endpoint (extracts Avl Bal from any SMS)
    const res  = await fetch('/api/sms/balance-sync', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ sms_text: smsText, account_number: accountNumber }),
    });
    const data = await res.json();

    if (res.ok) {
      alertEl.className = 'alert-box success';
      alertEl.textContent = `✅ Real balance ₹${formatAmount(data.balance)} synced directly from your bank SMS!`;
      alertEl.style.display = 'block';
      _applyBalance(data.balance, true);
      _setBalanceSourceBadge(true);
      inputEl.value = '';
      showToast('🏦 Real Balance Synced', `₹${formatAmount(data.balance)} — from your bank`, 'success');
      loadStats();
    } else if (res.status === 422) {
      // No Avl Bal in SMS — try full SMS parse (creates tx + syncs balance)
      const res2  = await fetch('/api/sms/parse', {
        method:  'POST',
        headers: { 'Content-Type': 'application/json' },
        body:    JSON.stringify({ sms_text: smsText, account_number: accountNumber }),
      });
      const data2 = await res2.json();
      if (res2.ok) {
        const realBal = data2.balance;
        const fromBank = !!data2.balance_from_bank;
        alertEl.className = 'alert-box success';
        alertEl.textContent = `✅ SMS parsed! ₹${formatAmount(data2.parsed.amount)} → ${data2.parsed.receiver_name}. Balance: ₹${formatAmount(realBal)}.${fromBank ? ' ✅ Real bank balance applied.' : ''}`;
        alertEl.style.display = 'block';
        _applyBalance(realBal, fromBank);
        _setBalanceSourceBadge(fromBank);
        inputEl.value = '';
        showToast('📱 SMS Parsed', `₹${formatAmount(data2.parsed.amount)} → ${data2.parsed.receiver_name}`, data2.is_flagged ? 'fraud' : 'success');
        loadStats();
      } else {
        alertEl.className = 'alert-box error';
        alertEl.textContent = `❌ ${data2.error || 'Could not parse SMS.'} ${data2.tip || ''}`;
        alertEl.style.display = 'block';
      }
    } else {
      alertEl.className = 'alert-box error';
      alertEl.textContent = `❌ ${data.error || 'Sync failed.'}`;
      alertEl.style.display = 'block';
    }
  } catch (e) {
    alertEl.className = 'alert-box error';
    alertEl.textContent = '❌ Network error.';
    alertEl.style.display = 'block';
  } finally {
    btn.disabled = false;
    spinner.classList.add('hidden');
    btnTxt.style.opacity = '1';
  }
}

function loadSmsExampleInQuick() {
  const examples = [
    'Rs.500.00 debited from A/c ...X1234 on 01-Apr-26 to VPA swiggy@icici Ref 4412345678. Avl Bal Rs.49,500.00',
    'INR 1,250.00 debited from your SBI A/c XX9876 on 01-04-2026 by UPI/google@oksbi. Ref 9887766554. Avl Bal Rs.48,250.00',
    'ICICI Bank: Rs.350.00 debited from Acct ...1234 for UPI to netflix@paytm on 01-APR-26. Ref 7766554433. Avl Bal INR 47,900.00',
    'Dear Customer, Rs.2,000 debited from Axis Bank A/c ...5678 for payment to amazon@okaxis. UTR 8877665544. Avl Bal Rs.45,900.00',
  ];
  const el = document.getElementById('quickSmsInput');
  if (el) el.value = examples[Math.floor(Math.random() * examples.length)];
}

// ── Page navigation ────────────────────────────────────────────────────────
function showPage(pageId) {
  // Hide all pages
  document.querySelectorAll('.page-view').forEach(p => p.classList.remove('active'));
  // Deactivate all nav items
  document.querySelectorAll('.nav-item').forEach(n => n.classList.remove('active'));

  // Show selected page
  const page = document.getElementById(`page-${pageId}`);
  if (page) page.classList.add('active');
  const nav  = document.getElementById(`nav-${pageId}`);
  if (nav)  nav.classList.add('active');

  // Lazy-load data/actions
  if (pageId === 'overview')     { loadStats(); loadTransactions(); }
  if (pageId === 'transactions')  loadTransactions();
  if (pageId === 'analytics')     { loadStats(); loadTransactions(); }
  if (pageId === 'sms')           { smsUnreadCount = 0; updateBellBadge(); loadNotifications(); }
  if (pageId === 'live-detect')   { loadLiveDetectFeed(); startLiveStatusPoller(); }
  if (pageId !== 'live-detect')   stopLiveStatusPoller();

  // Scroll to top
  const main = document.querySelector('.main-content');
  if (main) main.scrollTop = 0;
}

// ── Toasts ─────────────────────────────────────────────────────────────────
function showToast(title, body, type = 'info') {
  const icons = { info: 'ℹ️', success: '✅', error: '❌', fraud: '⚠️' };
  const el    = document.createElement('div');
  el.className = `toast${type === 'fraud' ? ' fraud' : ''}`;
  el.innerHTML = `
    <div class="toast-icon">${icons[type] || 'ℹ️'}</div>
    <div>
      <div class="toast-title">${esc(title)}</div>
      <div class="toast-body">${esc(String(body))}</div>
    </div>`;
  const cont = document.getElementById('toast-container');
  cont.appendChild(el);
  setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 350); }, 6000);
}

function showTransactionToast(tx, isFlagged, reasons) {
  const type  = isFlagged ? 'fraud' : 'success';
  const title = isFlagged ? '🚨 Suspicious Transaction!' : '💳 New Transaction';
  const body  = `₹${formatAmount(tx.amount)} → ${esc(tx.receiver_name)} (${maskAcct(tx.receiver_account)}) via ${tx.payment_type}`;
  showToast(title, body, type);
  if (isFlagged && reasons.length) {
    setTimeout(() => showToast('Fraud Reason', reasons[0], 'fraud'), 700);
  }
}

// ── Helpers ────────────────────────────────────────────────────────────────
function formatAmount(val) {
  if (!val && val !== 0) return '0.00';
  return Number(val).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function maskAcct(acct) {
  if (!acct) return '****';
  if (acct.length <= 4) return '****';
  return 'X'.repeat(acct.length - 4) + acct.slice(-4);
}

function formatTime(ts) {
  if (!ts) return '—';
  const d = new Date(ts);
  if (isNaN(d)) return ts;
  return d.toLocaleString('en-IN', {
    day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit',
  });
}

function esc(str) {
  if (typeof str !== 'string') return String(str || '');
  return str
    .replace(/&/g,'&amp;')
    .replace(/</g,'&lt;')
    .replace(/>/g,'&gt;')
    .replace(/"/g,'&quot;');
}

// ════════════════════════════════════════════════════════════════════
// AUTO-MONITOR — Real-Time Auto Detection
// ════════════════════════════════════════════════════════════════════

// ── Toggle auto-monitor on/off ────────────────────────────────────
async function toggleAutoMonitor() {
  const newState = !isAutoMonitor;
  try {
    const res = await fetch('/api/automonitor', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ account_number: accountNumber, enabled: newState }),
    });
    const data = await res.json();
    if (res.ok) {
      isAutoMonitor = newState;
      updateAutoMonitorUI();
      showToast(
        newState ? '🔍 Auto-Detection ON' : '⏸ Auto-Detection OFF',
        newState
          ? 'Transactions from Google Pay, PhonePe & banks will appear automatically.'
          : 'Auto-monitoring paused. Manual transactions still work.',
        newState ? 'success' : 'info'
      );
    } else {
      showToast('Error', data.error || 'Toggle failed', 'error');
    }
  } catch (e) {
    showToast('Error', 'Network error', 'error');
  }
}

// ── Update all UI elements that reflect auto-monitor state ────────
function updateAutoMonitorUI() {
  // Sidebar toggle
  const tog  = document.getElementById('autoMonitorToggle');
  const lbl  = document.getElementById('autoMonitorToggleLabel');
  const stat = document.getElementById('autoMonitorStatus');
  if (tog)  tog.classList.toggle('on', isAutoMonitor);
  if (lbl)  lbl.textContent = isAutoMonitor ? 'Active' : 'Enable';
  if (stat) stat.textContent = isAutoMonitor
    ? '✅ Monitoring your UPI ID & account for real-time transactions (every ~8 s).'
    : 'Enable to start detecting Google Pay, PhonePe & bank transactions automatically.';

  // Topbar chip
  const chip      = document.getElementById('liveChip');
  const radarDot  = document.getElementById('radarDot');
  const chipLabel = document.getElementById('liveChipLabel');
  if (chip)      { chip.className = `live-chip ${isAutoMonitor ? 'on' : 'off'}`; }
  if (radarDot)  { radarDot.className = `radar-dot${isAutoMonitor ? '' : ' off'}`; }
  if (chipLabel) { chipLabel.textContent = isAutoMonitor ? 'Live' : 'Paused'; }

  // Sidebar nav radar dot
  const navDot = document.getElementById('navLiveDot');
  if (navDot) {
    navDot.classList.toggle('hidden', !isAutoMonitor);
    navDot.className = `radar-dot${isAutoMonitor ? '' : ' off hidden'}`;
  }

  // Live-detect page toggle + status hero
  const ldToggle   = document.getElementById('ldToggle');
  const ldDot      = document.getElementById('ldRadarDot');
  const ldTitle    = document.getElementById('ldStatusTitle');
  const ldSub      = document.getElementById('ldStatusSub');
  if (ldToggle)   ldToggle.classList.toggle('on', isAutoMonitor);
  if (ldDot)      ldDot.className = `radar-dot${isAutoMonitor ? '' : ' off'}`;
  if (ldTitle)    ldTitle.textContent    = isAutoMonitor ? '🔍 Auto-Detection: LIVE' : 'Auto-Detection: Paused';
  if (ldTitle)    ldTitle.style.color    = isAutoMonitor ? 'var(--accent-green)' : '';
  if (ldSub)      ldSub.textContent      = isAutoMonitor
    ? 'Transactions from Google Pay, PhonePe, BHIM & bank SMS are detected automatically.'
    : 'Enable the toggle to start monitoring your account in real-time.';
}

// ── Periodic balance poll (every 20 s) ───────────────────────────
function startBalancePoll() {
  if (balancePollTimer) return;
  balancePollTimer = setInterval(async () => {
    try {
      const res  = await fetch(`/api/balance/${encodeURIComponent(accountNumber)}`);
      if (!res.ok) return;
      const data = await res.json();
      _applyBalance(data.balance);
      // Also sync freeze / auto-monitor state silently
      if (data.is_frozen !== undefined && data.is_frozen !== isFrozen) {
        isFrozen = data.is_frozen;
        updateFreezeUI();
      }
      if (data.auto_monitor !== undefined && data.auto_monitor !== isAutoMonitor) {
        isAutoMonitor = data.auto_monitor;
        updateAutoMonitorUI();
      }
    } catch (_) { /* silent */ }
  }, 8000);   // every 8 s as safety-net (WebSocket is primary real-time channel)
}


function _applyBalance(bal, isVerified = false) {
  const fmt = '₹' + formatAmount(bal);
  const now  = new Date().toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  const balIds = ['sidebarBalance', 'statBalance', 'ldBalance'];
  
  balIds.forEach(id => {
    const el = document.getElementById(id);
    if (!el) return;
    el.textContent = fmt;
    // Highlight effect if verified from bank
    if (isVerified) {
      el.style.transition = 'color .15s';
      el.style.color = '#4dfd96';
      setTimeout(() => { el.style.color = ''; }, 1500);
    }
  });

  // Update Detail Card sub-balances
  const avail = document.getElementById('statAvail');
  if (avail) avail.textContent = fmt;

  // Update Sync Status Badge
  const syncStatus = document.getElementById('balance-sync-status');
  if (syncStatus) {
    const text = syncStatus.querySelector('.status-text');
    if (isVerified) {
      syncStatus.className = 'sync-status verified';
      if (text) text.textContent = 'Bank Verified';
      syncStatus.title = 'Authoritative balance synced from bank server';
    } else {
      syncStatus.className = 'sync-status active';
      if (text) text.textContent = 'Live Syncing';
      syncStatus.title = 'Estimated balance based on local activity';
    }
  }

  setText('sidebarBalSub', 'Live • ' + now);
  setText('ldBalSub',      'Live • ' + now);
}


// ── Live-status poller for the Live Detection page ───────────────
function startLiveStatusPoller() {
  if (liveStatusTimer) return;
  liveStatusTimer = setInterval(async () => {
    try {
      const res  = await fetch(`/api/live-status/${encodeURIComponent(accountNumber)}`);
      if (!res.ok) return;
      const data = await res.json();
      _applyBalance(data.balance);
      setText('ldTotal',   data.total_transactions);
      setText('ldFlagged', data.flagged_transactions);
      if (data.last_transaction_at) {
        const last = allTransactions[0];
        setText('ldLastTx',     last ? esc(last.receiver_name) : '—');
        setText('ldLastTxTime', formatTime(data.last_transaction_at));
      }
    } catch (_) { /* silent */ }
  }, 8000);
}

function stopLiveStatusPoller() {
  if (liveStatusTimer) { clearInterval(liveStatusTimer); liveStatusTimer = null; }
}

// ── Load live-detect feed (most recent auto & manual txs) ─────────
async function loadLiveDetectFeed() {
  try {
    const res  = await fetch(`/api/transactions/${encodeURIComponent(accountNumber)}?per_page=20`);
    if (!res.ok) return;
    const data = await res.json();
    const txs  = data.transactions || [];
    const wrap = document.getElementById('liveDetectFeed');
    if (!wrap) return;
    if (txs.length === 0) {
      wrap.innerHTML = `<div class="empty-state"><div class="big-icon">📭</div>No transactions yet. Enable auto-detection or paste a bank SMS.</div>`;
      return;
    }
    wrap.innerHTML = txs.slice(0, 20).map(tx => {
      const srcIcon = _sourceIcon(tx);
      return `<div class="tx-item ${tx.is_flagged ? 'flagged' : ''}">
        <div class="tx-icon ${tx.status.toLowerCase()}">${_statusIcon(tx.status)}</div>
        <div class="tx-info">
          <div class="tx-receiver">${esc(tx.receiver_name)} ${tx.is_flagged ? '<span class="badge badge-flagged" style="font-size:.68rem;">🚨</span>' : ''}</div>
          <div class="tx-meta">${srcIcon} ${esc(tx.channel || tx.payment_type)} · ${formatTime(tx.timestamp)}</div>
        </div>
        <div class="tx-amount-col">
          <div class="tx-amount neg">₹${formatAmount(tx.amount)}</div>
          <span class="badge badge-${tx.status.toLowerCase()}" style="font-size:.7rem;">${tx.status}</span>
        </div>
      </div>`;
    }).join('');
    const feedStatus = document.getElementById('ldFeedStatus');
    if (feedStatus) feedStatus.textContent = `${txs.length} transactions · last: ${formatTime(txs[0]?.timestamp)}`;
  } catch (e) {
    console.error('loadLiveDetectFeed:', e);
  }
}

function _statusIcon(status) {
  return { SUCCESS: '✅', FAILED: '❌', PENDING: '⏳' }[status] || '❓';
}

function _sourceIcon(tx) {
  const ch = (tx.channel || '').toLowerCase();
  if (ch.includes('google')) return '🇬';
  if (ch.includes('phonepe')) return '📱';
  if (ch.includes('paytm'))  return '💳';
  if (ch.includes('sms'))    return '📩';
  if (ch.includes('webhook')) return '🔗';
  return '💸';
}

// ── SMS Parse & Record ────────────────────────────────────────────
async function parseSms() {
  const smsText = document.getElementById('smsPasteInput').value.trim();
  const alertEl = document.getElementById('smsParseAlert');
  const btn     = document.getElementById('smsParseBtn');
  const spinner = document.getElementById('smsParseSpinner');
  const btnTxt  = document.getElementById('smsParseBtnTxt');
  const preview = document.getElementById('smsParsedPreview');
  const content = document.getElementById('smsParsedContent');

  if (!smsText) {
    alertEl.className = 'alert-box error';
    alertEl.textContent = '❌ Please paste a bank SMS first.';
    alertEl.style.display = 'block';
    return;
  }

  btn.disabled = true;
  spinner.classList.remove('hidden');
  btnTxt.style.opacity = '.4';
  alertEl.style.display = 'none';
  preview.classList.add('hidden');

  try {
    const res  = await fetch('/api/sms/parse', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ sms_text: smsText, account_number: accountNumber }),
    });
    const data = await res.json();
    if (res.ok) {
      alertEl.className = 'alert-box success';
      alertEl.textContent = `✅ SMS parsed! ₹${formatAmount(data.parsed.amount)} → ${data.parsed.receiver_name} via ${data.parsed.payment_type}${data.is_flagged ? ' ⚠️ Fraud flagged!' : ''}`;
      alertEl.style.display = 'block';
      // Show breakdown
      const p = data.parsed;
      content.innerHTML = [
        `<span class="text-sec">Amount:</span> <strong>₹${formatAmount(p.amount)}</strong>`,
        `<span class="text-sec">Receiver:</span> <strong>${esc(p.receiver_name)}</strong>`,
        `<span class="text-sec">UPI/Account:</span> <strong>${esc(p.receiver_account)}</strong>`,
        `<span class="text-sec">Method:</span> <strong>${esc(p.payment_type)}</strong>`,
        p.transaction_id ? `<span class="text-sec">Ref:</span> <strong>${esc(p.transaction_id)}</strong>` : '',
        `<span class="text-sec">Balance After:</span> <strong class="text-green">₹${formatAmount(data.balance)}</strong>`,
      ].filter(Boolean).join('<br>');
      preview.classList.remove('hidden');
      showToast('📱 SMS Parsed', `₹${formatAmount(p.amount)} → ${p.receiver_name}`, data.is_flagged ? 'fraud' : 'success');
      loadLiveDetectFeed();
      loadStats();
      document.getElementById('smsPasteInput').value = '';
    } else {
      alertEl.className = 'alert-box error';
      alertEl.textContent = `❌ ${data.error || 'Parse failed.'} ${data.tip || ''}`;
      alertEl.style.display = 'block';
    }
  } catch (e) {
    alertEl.className = 'alert-box error';
    alertEl.textContent = '❌ Network error.';
    alertEl.style.display = 'block';
  } finally {
    btn.disabled = false;
    spinner.classList.add('hidden');
    btnTxt.style.opacity = '1';
  }
}

function loadSmsExample() {
  const examples = [
    'Rs.500.00 debited from A/c ...X1234 on 01-Apr-26 to VPA swiggy@icici Ref 4412345678. Avl Bal Rs.49,500.00',
    'INR 1,250.00 debited from your SBI A/c XX9876 on 01-04-2026 by UPI/google@oksbi. Ref No 9887766554.',
    'ICICI Bank: Rs.350.00 debited from Acct ...1234 for UPI payment to netflix@paytm on 01-APR-26. Ref 7766554433.',
    'Dear Customer, Rs.2,000 has been debited from your Axis Bank A/c ...5678 for payment to amazon@okaxis. UTR 8877665544.',
  ];
  document.getElementById('smsPasteInput').value = examples[Math.floor(Math.random() * examples.length)];
}

// ── UPI Webhook (manual UPI entry) ────────────────────────────────
async function submitWebhook() {
  const alertEl = document.getElementById('webhookAlert');
  const btn     = document.getElementById('webhookBtn');
  const spinner = document.getElementById('webhookSpinner');
  const btnTxt  = document.getElementById('webhookBtnTxt');

  const amount = parseFloat(document.getElementById('wh_amount').value);
  if (!amount || amount <= 0) {
    alertEl.className = 'alert-box error';
    alertEl.textContent = '❌ Valid amount required.';
    alertEl.style.display = 'block';
    return;
  }

  btn.disabled = true;
  spinner.classList.remove('hidden');
  btnTxt.style.opacity = '.4';
  alertEl.style.display = 'none';

  const payload = {
    account_number:   accountNumber,
    receiver_name:    document.getElementById('wh_receiver_name').value.trim() || 'UPI Payee',
    receiver_account: document.getElementById('wh_receiver_upi').value.trim()  || 'upi@bank',
    amount:           amount,
    channel:          document.getElementById('wh_channel').value,
    status:           document.getElementById('wh_status').value,
    payment_type:     'UPI',
  };

  try {
    const res  = await fetch('/api/webhook/upi', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify(payload),
    });
    const data = await res.json();
    if (res.ok) {
      alertEl.className = 'alert-box success';
      alertEl.textContent = `✅ Payment detected via ${payload.channel}! ₹${formatAmount(amount)} → ${payload.receiver_name}. Balance: ₹${formatAmount(data.balance)}`;
      alertEl.style.display = 'block';
      showToast('📲 Payment Detected', `₹${formatAmount(amount)} via ${payload.channel}`, data.is_flagged ? 'fraud' : 'success');
      // Clear form
      ['wh_receiver_name','wh_receiver_upi','wh_amount'].forEach(id => {
        const el = document.getElementById(id); if (el) el.value = '';
      });
      loadLiveDetectFeed();
      loadStats();
    } else {
      alertEl.className = 'alert-box error';
      alertEl.textContent = `❌ ${data.error || 'Submission failed.'}`;
      alertEl.style.display = 'block';
    }
  } catch (e) {
    alertEl.className = 'alert-box error';
    alertEl.textContent = '❌ Network error.';
    alertEl.style.display = 'block';
  } finally {
    btn.disabled = false;
    spinner.classList.add('hidden');
    btnTxt.style.opacity = '1';
  }
}

/* ════════════════════════════════════════════════════════════════════════════
   QR PAY — Google Pay-style Payment Flow
   ════════════════════════════════════════════════════════════════════════════ */

// ── QR Pay state ─────────────────────────────────────────────────────────────
// (State moved to top for initialization safety)

// ── Store latest balance for PIN overlay ─────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  const _origApply = window._applyBalance;
  if (typeof _origApply === 'function') {
    window._applyBalance = function(bal, flash) {
      qrPayState.currentBalance = bal;
      _origApply(bal, flash);
    };
  }
});

// ── Mobile input live handler ────────────────────────────────────────────────
function qpMobileInput(val) {
  const clean = val.replace(/\D/g, '').slice(0, 10);
  document.getElementById('qpMobile').value = clean;
  if (clean.length === 10) lookupReceiver();
  else hideReceiverCard();
}

// ── Look up receiver by mobile number ───────────────────────────────────────
async function lookupReceiver() {
  const mobile = document.getElementById('qpMobile').value.trim();
  if (!mobile || mobile.length < 6) {
    showQpAlert('Please enter a valid mobile number.', 'error');
    return;
  }
  const btn = document.getElementById('qpLookupBtn');
  btn.textContent = '…';
  btn.disabled = true;
  try {
    const res  = await fetch(
      `/api/contacts/${encodeURIComponent(accountNumber)}?mobile=${encodeURIComponent(mobile)}`
    );
    const data = await res.json();
    if (res.ok) {
      qp.receiverName   = data.name;
      qp.receiverMobile = mobile;
      qp.receiverUpi    = data.upi_id || '';
      qp.isKnown        = data.found;
      if (data.upi_id) document.getElementById('qpUpiId').value = data.upi_id;
      showReceiverCard(data.name, data.mobile, data.found);
      clearQpAlert();
    }
  } catch (e) {
    showQpAlert('Network error. Could not look up receiver.', 'error');
  } finally {
    btn.textContent = 'Look up';
    btn.disabled = false;
  }
}

function showReceiverCard(name, maskedMobile, isKnown) {
  document.getElementById('qpReceiverName').textContent  = name;
  document.getElementById('qpReceiverMobile').textContent = maskedMobile;
  document.getElementById('qpAvatar').textContent         = name.charAt(0).toUpperCase();
  document.getElementById('qpReceiverCard').classList.remove('hidden');
  document.getElementById('qpUnknownBadge').classList.toggle('hidden', isKnown);
}

function hideReceiverCard() {
  document.getElementById('qpReceiverCard').classList.add('hidden');
  qrPayState.receiverName = '';
  qrPayState.receiverMobile = '';
  qrPayState.receiverUpi = '';
}

function showQpAlert(msg, type) {
  const el = document.getElementById('qpAlert');
  el.className = `alert-box ${type}`;
  el.textContent = (type === 'error' ? '❌ ' : '✅ ') + msg;
  el.style.display = 'block';
}
function clearQpAlert() {
  document.getElementById('qpAlert').style.display = 'none';
}
function maskMobileDisplay(m) {
  if (!m) return '';
  if (m.length <= 4) return '****';
  return m.slice(0, 2) + '*'.repeat(m.length - 4) + m.slice(-2);
}

// ── Proceed to confirmation ──────────────────────────────────────────────────
function qpProceed() {
  const amount = parseFloat(document.getElementById('qpAmount').value);
  const mobile = document.getElementById('qpMobile').value.trim();
  const upi    = document.getElementById('qpUpiId').value.trim();

  if (!qrPayState.receiverName) {
    showQpAlert('Please look up a receiver first.', 'error'); return;
  }
  if (!amount || amount <= 0) {
    showQpAlert('Please enter a valid amount.', 'error'); return;
  }
  if (!mobile && !upi) {
    showQpAlert('Mobile number or UPI ID is required.', 'error'); return;
  }

  qrPayState.amount         = amount;
  qrPayState.receiverMobile = mobile;
  qrPayState.receiverUpi    = upi || qrPayState.receiverUpi;

  document.getElementById('confReceiverName').textContent = qrPayState.receiverName;
  document.getElementById('confAvatar').textContent       = qrPayState.receiverName.charAt(0).toUpperCase();
  document.getElementById('confAmount').textContent       = '₹' + formatAmount(amount);
  document.getElementById('confMobile').textContent       = maskMobileDisplay(mobile);
  document.getElementById('confUpi').textContent          = qrPayState.receiverUpi ? 'UPI: ' + qrPayState.receiverUpi : '';

  document.getElementById('qpConfirmPane').style.display = 'flex';
  clearQpAlert();
  document.getElementById('qpConfirmPane').scrollIntoView({ behavior: 'smooth' });
}

function qpResetConfirm() {
  document.getElementById('qpConfirmPane').style.display = 'none';
}

// ── PIN Overlay ───────────────────────────────────────────────────────────────
function openPinOverlay() {
  document.getElementById('pinReceiverName').textContent =
    qrPayState.receiverName + (!qrPayState.isKnown ? ' ⚠' : '');
  document.getElementById('pinAmountDisplay').textContent =
    '₹' + formatAmount(qrPayState.amount);
  document.getElementById('pinUpiSub').textContent =
    qrPayState.receiverUpi
      ? 'UPI: ' + qrPayState.receiverUpi
      : maskMobileDisplay(qrPayState.receiverMobile) + '@upi';

  const balEl = document.getElementById('pinBalanceDisplay');
  balEl.textContent = '₹ ● ● ● ● ●';

  resetPinState();
  document.getElementById('pinOverlay').classList.remove('hidden');
}

function closePinOverlay() {
  document.getElementById('pinOverlay').classList.add('hidden');
  resetPinState();
}

function resetPinState() {
  qrPayState.pinBuffer   = '';
  qrPayState.pinAttempts = 0;
  updatePinDots();
  hidePinError();
  document.getElementById('pinLockedBanner').classList.add('hidden');
  const kp = document.getElementById('pinKeypad');
  kp.style.opacity       = '1';
  kp.style.pointerEvents = 'auto';
}

function pinKey(digit) {
  if (qrPayState.pinBuffer.length >= 4) return;
  qrPayState.pinBuffer += digit;
  updatePinDots();
  if (qrPayState.pinBuffer.length === 4) {
    setTimeout(() => submitPin(), 200);
  }
}

function pinBackspace() {
  qrPayState.pinBuffer = qrPayState.pinBuffer.slice(0, -1);
  updatePinDots();
}

function updatePinDots() {
  for (let i = 0; i < 4; i++) {
    document.getElementById('pd' + i)
      .classList.toggle('filled', i < qrPayState.pinBuffer.length);
  }
}

function showPinError(msg) {
  const el = document.getElementById('pinErrorMsg');
  el.textContent = msg;
  el.classList.remove('hidden');
  el.style.animation = 'none';
  el.offsetHeight;
  el.style.animation = '';
  setTimeout(() => { qrPayState.pinBuffer = ''; updatePinDots(); }, 650);
}

function hidePinError() {
  const el = document.getElementById('pinErrorMsg');
  el.classList.add('hidden');
  el.textContent = '';
}

// ── Submit PIN ────────────────────────────────────────────────────────────────
async function submitPin() {
  const pin = qrPayState.pinBuffer;
  if (pin.length !== 4) return;

  const kp = document.getElementById('pinKeypad');
  kp.style.opacity       = '0.5';
  kp.style.pointerEvents = 'none';
  hidePinError();

  const payload = {
    sender_account:  accountNumber,
    receiver_name:   qrPayState.receiverName,
    receiver_mobile: qrPayState.receiverMobile,
    receiver_upi:    qrPayState.receiverUpi,
    amount:          qrPayState.amount,
    pin:             pin,
  };

  try {
    const res  = await fetch('/api/pay/qr', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify(payload),
    });
    const data = await res.json();

    if (res.ok) {
      // ── SUCCESS ──────────────────────────────────────────────────────────
      closePinOverlay();
      qpResetConfirm();
      if (data.balance != null) {
        _applyBalance(data.balance, false);
        qrPayState.currentBalance = data.balance;
      }
      showResultOverlay('success', data);
      loadStats();
      loadTransactions();

    } else if (res.status === 401 && data.incorrect_pin) {
      // ── WRONG PIN ────────────────────────────────────────────────────────
      const rem = data.attempts_remaining ?? 1;
      showPinError(`Incorrect PIN — ${rem} attempt${rem !== 1 ? 's' : ''} remaining`);
      kp.style.opacity       = '1';
      kp.style.pointerEvents = 'auto';

    } else if (res.status === 429 && data.locked) {
      // ── LOCKED ───────────────────────────────────────────────────────────
      const mins = Math.ceil((data.retry_after || 300) / 60);
      kp.style.opacity       = '0.3';
      kp.style.pointerEvents = 'none';
      const banner = document.getElementById('pinLockedBanner');
      banner.textContent = `🔒 Too many wrong PINs. Try again in ${mins} min.`;
      banner.classList.remove('hidden');
      hidePinError();

    } else if (res.status === 402) {
      showPinError('Insufficient balance for this payment.');
      kp.style.opacity       = '1';
      kp.style.pointerEvents = 'auto';
    } else if (res.status === 403 && data.is_frozen) {
      closePinOverlay();
      showToast('🧊 Account Frozen', 'Unfreeze your account first.', 'error');
    } else {
      showPinError(data.error || 'Payment failed. Try again.');
      kp.style.opacity       = '1';
      kp.style.pointerEvents = 'auto';
    }
  } catch (e) {
    showPinError('Network error. Check connection.');
    kp.style.opacity       = '1';
    kp.style.pointerEvents = 'auto';
  }
}

// ── Payment Result Overlay ───────────────────────────────────────────────────
function showResultOverlay(type, data) {
  const overlay  = document.getElementById('resultOverlay');
  const circle   = document.getElementById('resultCircle');
  const titleEl  = document.getElementById('resultTitle');
  const detailEl = document.getElementById('resultDetail');
  const ok       = (type === 'success');

  circle.className    = `result-circle ${ok ? 'success' : 'failure'}`;
  circle.textContent  = ok ? '✔' : '✖';
  titleEl.className   = `result-title ${ok ? 'success' : 'failure'}`;
  titleEl.textContent = ok ? 'Payment Successful' : 'Payment Failed';

  const now = new Date().toLocaleTimeString('en-IN', { hour12: true });
  if (ok) {
    detailEl.innerHTML = `
      <div class="result-row"><span class="lbl">To</span><span class="val">${esc(data.receiver_name || qrPayState.receiverName)}</span></div>
      <div class="result-row"><span class="lbl">Amount</span><span class="val" style="color:var(--accent-green);">−₹${formatAmount(data.amount || qrPayState.amount)}</span></div>
      <div class="result-row"><span class="lbl">Via</span><span class="val">${esc(maskMobileDisplay(qrPayState.receiverMobile) || data.receiver_upi || '—')}</span></div>
      <div class="result-row"><span class="lbl">New Balance</span><span class="val">₹${data.balance != null ? formatAmount(data.balance) : '—'}</span></div>
      <div class="result-row"><span class="lbl">Time</span><span class="val">${now}</span></div>
      ${data.is_flagged ? '<div class="result-row"><span class="lbl" style="color:var(--accent-amber);">⚠ Flagged</span><span class="val" style="color:var(--accent-amber);">Suspicious activity</span></div>' : ''}
    `;
  } else {
    detailEl.innerHTML = `
      <div class="result-row"><span class="lbl">Reason</span><span class="val" style="color:var(--accent-red);">${esc(data.error || 'Unknown error')}</span></div>
      <div class="result-row"><span class="lbl">Time</span><span class="val">${now}</span></div>
    `;
  }
  overlay.classList.remove('hidden');
}

function closeResultOverlay() {
  document.getElementById('resultOverlay').classList.add('hidden');
  document.getElementById('qpMobile').value = '';
  document.getElementById('qpAmount').value = '';
  document.getElementById('qpUpiId').value  = '';
  hideReceiverCard();
  qpResetConfirm();
  showPage('qrpay');
}

// ── Camera / QR Scanner ───────────────────────────────────────────────────────
async function openCameraScanner() {
  const container = document.getElementById('cameraOverlay');
  container.classList.remove('hidden');
  
  // ── Secure Context Check ──
  if (!window.isSecureContext && window.location.hostname !== 'localhost') {
    showToast('Secure Context Required', 'Camera access requires HTTPS or localhost.', 'error');
    container.classList.add('hidden');
    return;
  }

  try {
    // 1st attempt: strict environment (rear) camera
    qrPayState.cameraStream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: 'environment' }, width: { ideal: 640 }, height: { ideal: 640 } },
    });
  } catch (err) {
    console.warn('Initial camera access failed:', err);
    try {
      // 2nd attempt: any camera (user/any)
      qrPayState.cameraStream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 640 }, height: { ideal: 640 } },
      });
    } catch (err2) {
      console.error('Final camera access failed:', err2);
      
      // Still failed — show the "Mock Scan" option if in development or hardware issue
      showToast('Camera Error', 'Hardware blocked or no camera found. Showing mock scan option.', 'error');
      
      // Make the mock scan button visible inside the camera overlay as a fallback
      const mockBtn = document.getElementById('mockScanBtn');
      if (mockBtn) mockBtn.classList.remove('hidden');
      return;
    }
  }

  // ── Success: Start Stream ──
  const video = document.getElementById('cameraVideo');
  video.srcObject = qrPayState.cameraStream;
  await video.play();
  startQrScanLoop();
  
  // Hide mock button if it was shown previously
  const mockBtn = document.getElementById('mockScanBtn');
  if (mockBtn) mockBtn.classList.add('hidden');
}

function mockQrScan() {
  closeCamera();
  const examples = [
    '{"name":"Harinath S","mobile":"42140325313","upi":"harinath@okaxis","amount":"100"}',
    '{"name":"Jane Doe","mobile":"9876543210","upi":"jane@paytm","amount":"50"}',
    'upi://pay?pa=test@okaxis&pn=Test%20User&am=10.00&tr=12345',
    '8888888888'
  ];
  const choice = examples[Math.floor(Math.random() * examples.length)];
  handleScannedQR(choice);
  showToast('🛠️ Mock Scan', 'Simulated a successful QR detection.', 'info');
}

function closeCamera() {
  if (qrPayState.cameraStream) {
    qrPayState.cameraStream.getTracks().forEach(t => t.stop());
    qrPayState.cameraStream = null;
  }
  if (qrPayState.scanLoop) {
    cancelAnimationFrame(qrPayState.scanLoop);
    qrPayState.scanLoop = null;
  }
  document.getElementById('cameraOverlay').classList.add('hidden');
}

function startQrScanLoop() {
  const video  = document.getElementById('cameraVideo');
  const canvas = document.getElementById('cameraCanvas');
  const ctx    = canvas.getContext('2d');

  function scan() {
    if (!qrPayState.cameraStream) return;
    if (video.readyState >= video.HAVE_ENOUGH_DATA) {
      canvas.width  = video.videoWidth;
      canvas.height = video.videoHeight;
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
      if (typeof jsQR !== 'undefined') {
        const imgData = ctx.getImageData(0, 0, canvas.width, canvas.height);
        const code = jsQR(imgData.data, imgData.width, imgData.height,
          { inversionAttempts: 'dontInvert' });
        if (code && code.data) {
          closeCamera();
          handleScannedQR(code.data);
          return;
        }
      }
    }
    qrPayState.scanLoop = requestAnimationFrame(scan);
  }
  qrPayState.scanLoop = requestAnimationFrame(scan);
}

function handleScannedQR(rawData) {
  let mobile = '', upi = '', name = '', amount = '';

  try {
    const j = JSON.parse(rawData);
    mobile = j.mobile || j.phone || '';
    upi    = j.upi    || j.vpa  || '';
    name   = j.name   || '';
    amount = j.amount || '';
  } catch (_) {
    if (/^upi:\/\//i.test(rawData)) {
      try {
        const u  = new URL(rawData.replace(/^upi:\/\//i, 'https://dummy/'));
        upi      = u.searchParams.get('pa') || '';
        name     = u.searchParams.get('pn') || '';
        amount   = u.searchParams.get('am') || '';
        const m  = upi.match(/^(\d{10})@/);
        if (m) mobile = m[1];
      } catch (_) {}
    } else if (/^\d{10}$/.test(rawData.trim())) {
      mobile = rawData.trim();
    } else if (rawData.includes('@')) {
      upi = rawData.trim();
    }
  }

  if (mobile) document.getElementById('qpMobile').value = mobile;
  if (upi)    document.getElementById('qpUpiId').value  = upi;
  if (amount) document.getElementById('qpAmount').value = amount;

  showPage('qrpay');
  showToast('📷 QR Scanned', `Detected: ${name || upi || mobile}`, 'success');

  if (name && (mobile || upi)) {
    qrPayState.receiverName   = name;
    qrPayState.receiverMobile = mobile;
    qrPayState.receiverUpi    = upi;
    qrPayState.isKnown        = false;
    showReceiverCard(name, maskMobileDisplay(mobile) || upi, false);
  } else if (mobile) {
    lookupReceiver();
  } else if (upi) {
    const shortName    = upi.split('@')[0];
    qrPayState.receiverName    = shortName;
    qrPayState.receiverUpi     = upi;
    qrPayState.receiverMobile  = '';
    qrPayState.isKnown         = false;
    showReceiverCard(shortName, upi, false);
  }
}

// ── Change PIN page ───────────────────────────────────────────────────────────
async function savePinChange() {
  const newPin  = document.getElementById('newPinInput').value.trim();
  const confPin = document.getElementById('confirmPinInput').value.trim();
  const alertEl = document.getElementById('setPinAlert');
  alertEl.style.display = 'none';

  if (!/^\d{4}$/.test(newPin)) {
    alertEl.className = 'alert-box error';
    alertEl.textContent = '❌ PIN must be exactly 4 numeric digits.';
    alertEl.style.display = 'block';
    return;
  }
  if (newPin !== confPin) {
    alertEl.className = 'alert-box error';
    alertEl.textContent = '❌ PINs do not match. Please re-enter.';
    alertEl.style.display = 'block';
    return;
  }

  try {
    const res  = await fetch(`/api/user/${encodeURIComponent(accountNumber)}/set-pin`, {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ pin: newPin }),
    });
    const data = await res.json();
    if (res.ok) {
      alertEl.className = 'alert-box success';
      alertEl.textContent = '✅ PIN changed successfully!';
      alertEl.style.display = 'block';
      document.getElementById('newPinInput').value     = '';
      document.getElementById('confirmPinInput').value = '';
      showToast('🔐 PIN Updated', 'Your new 4-digit payment PIN is active.', 'success');
    } else {
      alertEl.className = 'alert-box error';
      alertEl.textContent = `❌ ${data.error || 'Failed to update PIN.'}`;
      alertEl.style.display = 'block';
    }
  } catch (e) {
    alertEl.className = 'alert-box error';
    alertEl.textContent = '❌ Network error. Please try again.';
    alertEl.style.display = 'block';
  }
}

/* ════════════════════════════════════════════════════════════════════════════
   PAYMENT PAGES — Send to Mobile · Pay Bills · Bank Transfer
   ════════════════════════════════════════════════════════════════════════════ */

// Undo state registry: prefix → { txId, timer, secs }
const _undoState = {};

// ── WebSocket: listen for finalize / cancel events ───────────────────────────
function _initPaymentSocketListeners() {
  if (!socket) return;

  socket.on('transaction_finalized', (data) => {
    const prefix = _findPrefixByTxId(data.transaction_id);
    if (!prefix) return;
    _clearUndoTimer(prefix);
    _markUndoDone(prefix, 'success', '✅ Transaction Completed!',
      `₹${formatAmount(data.transaction?.amount)} sent successfully.`);
    loadStats(); loadTransactions();
  });

  socket.on('transaction_cancelled', (data) => {
    const prefix = _findPrefixByTxId(data.transaction_id);
    if (!prefix) return;
    _clearUndoTimer(prefix);
    _markUndoDone(prefix, 'cancelled', '↩ Transaction Cancelled',
      `₹${formatAmount(data.amount_refunded)} refunded to your account.`);
    if (data.balance != null) _applyBalance(data.balance, false);
    loadStats(); loadTransactions();
  });
}

function _findPrefixByTxId(txId) {
  return Object.keys(_undoState).find(k => _undoState[k]?.txId === txId) || null;
}

// ── Risk badge helper ─────────────────────────────────────────────────────────
function _buildRiskBadges(data) {
  const RISK_COLORS  = { low: '#10b981', medium: '#f59e0b', high: '#ef4444' };
  const TAG_COLORS   = { trusted: '#10b981', unknown: '#94a3b8', risky: '#ef4444' };
  const TAG_EMOJIS   = { trusted: '🟢', unknown: '🟡', risky: '🔴' };

  const score = data.risk_score ?? 0;
  const level = (data.risk_level || 'low').toLowerCase();
  const tag   = (data.receiver_tag || 'unknown').toLowerCase();
  const rColor = RISK_COLORS[level] || '#94a3b8';
  const tColor = TAG_COLORS[tag]    || '#94a3b8';

  return `
    <div style="padding:.4rem .9rem;border-radius:100px;background:${rColor}22;border:1px solid ${rColor};color:${rColor};font-weight:700;font-size:.78rem;">
      Risk Score: ${score}/100 · ${level.toUpperCase()}
    </div>
    <div style="padding:.4rem .9rem;border-radius:100px;background:${tColor}22;border:1px solid ${tColor};color:${tColor};font-weight:700;font-size:.78rem;">
      ${TAG_EMOJIS[tag] || '🟡'} ${tag.charAt(0).toUpperCase() + tag.slice(1)} Receiver
    </div>
    ${data.is_flagged ? '<div style="padding:.4rem .9rem;border-radius:100px;background:#ef444422;border:1px solid #ef4444;color:#ef4444;font-weight:700;font-size:.78rem;">🚨 Fraud Alert</div>' : ''}`;
}

function _buildDetailGrid(pairs) {
  return pairs.map(([k, v]) =>
    `<div style="background:var(--bg-main);padding:.5rem .75rem;border-radius:8px;">
       <div style="font-size:.72rem;color:var(--text-muted);margin-bottom:.2rem;">${k}</div>
       <div style="font-weight:700;font-size:.88rem;">${v}</div>
     </div>`).join('');
}

// ── Undo countdown timer ──────────────────────────────────────────────────────
function _startUndoCountdown(prefix, txId, seconds) {
  _undoState[prefix] = { txId, secs: seconds };
  const timerEl = document.getElementById(`${prefix}UndoTimer`);
  const undoSec = document.getElementById(`${prefix}UndoSection`);
  const undoBtn = document.getElementById(`${prefix}UndoBtn`);

  const t = setInterval(() => {
    const state = _undoState[prefix];
    if (!state || state.txId !== txId) { clearInterval(t); return; }
    state.secs--;
    if (timerEl) timerEl.textContent = Math.max(0, state.secs);
    if (state.secs <= 0) {
      clearInterval(t);
      if (undoSec) {
        undoSec.innerHTML = `<div style="color:var(--text-muted);font-size:.88rem;font-weight:600;">⏰ Undo window expired — transaction being processed.</div>`;
      }
      if (undoBtn) undoBtn.disabled = true;
    }
  }, 1000);
  _undoState[prefix].timer = t;
}

function _clearUndoTimer(prefix) {
  const state = _undoState[prefix];
  if (state?.timer) clearInterval(state.timer);
}

function _markUndoDone(prefix, result, title, desc) {
  const resultTitle = document.getElementById(`${prefix}ResultTitle`);
  const resultDesc  = document.getElementById(`${prefix}ResultDesc`);
  const resultEmoji = document.getElementById(`${prefix}ResultEmoji`);
  const undoSection = document.getElementById(`${prefix}UndoSection`);
  if (resultTitle) resultTitle.textContent = title;
  if (resultDesc)  resultDesc.textContent  = desc;
  if (resultEmoji) resultEmoji.textContent  = result === 'success' ? '✅' : '↩';
  if (undoSection) undoSection.style.display = 'none';
}

// ── Generic undo caller ───────────────────────────────────────────────────────
async function undoPayment(prefix) {
  const state = _undoState[prefix];
  if (!state?.txId) { showToast('Error', 'No active transaction to undo.', 'error'); return; }

  const btn = document.getElementById(`${prefix}UndoBtn`);
  if (btn) { btn.disabled = true; btn.textContent = '⏳ Cancelling…'; }

  try {
    const res  = await fetch(`/api/transaction/${encodeURIComponent(state.txId)}/undo`, { method: 'POST' });
    const data = await res.json();
    if (res.ok) {
      _clearUndoTimer(prefix);
      _markUndoDone(prefix, 'cancelled', '↩ Transaction Cancelled',
        `₹${formatAmount(data.amount_refunded)} refunded.`);
      if (data.balance != null) _applyBalance(data.balance, false);
      showToast('↩ Undone', `₹${formatAmount(data.amount_refunded)} refunded to your account.`, 'success');
      loadStats(); loadTransactions();
    } else {
      if (btn) { btn.disabled = false; btn.textContent = '↩ Undo Transaction'; }
      showToast('Undo Failed', data.error || 'Could not cancel.', 'error');
    }
  } catch (e) {
    if (btn) { btn.disabled = false; btn.textContent = '↩ Undo Transaction'; }
    showToast('Error', 'Network error during undo.', 'error');
  }
}

// ── Show payment result pane ──────────────────────────────────────────────────
function _showPayResult(prefix, data, descHtml, detailPairs) {
  const pane   = document.getElementById(`${prefix}ResultPane`);
  const riskEl = document.getElementById(`${prefix}RiskRow`);
  const detEl  = document.getElementById(`${prefix}Details`);
  const flagged = data.is_flagged;

  // Style card border based on risk
  const card = document.getElementById(`${prefix}ResultCard`);
  if (card) {
    card.style.borderColor = flagged ? 'rgba(239,68,68,0.4)' : 'rgba(16,185,129,0.4)';
    card.style.background  = flagged ? 'rgba(239,68,68,0.04)' : 'rgba(16,185,129,0.04)';
  }

  if (document.getElementById(`${prefix}ResultEmoji`))
    document.getElementById(`${prefix}ResultEmoji`).textContent = flagged ? '⚠️' : '✅';
  if (document.getElementById(`${prefix}ResultTitle`))
    document.getElementById(`${prefix}ResultTitle`).textContent = flagged ? 'Payment Initiated — Fraud Alert!' : 'Payment Initiated!';
  if (document.getElementById(`${prefix}ResultDesc`))
    document.getElementById(`${prefix}ResultDesc`).innerHTML = descHtml;

  if (riskEl) riskEl.innerHTML = _buildRiskBadges(data);
  if (detEl)  detEl.innerHTML  = _buildDetailGrid(detailPairs);

  if (pane) pane.style.display = 'flex';

  _startUndoCountdown(prefix, data.transaction_id, data.undo_window_sec ?? 10);

  if (flagged) {
    showToast('🚨 Fraud Alert', `Risk: ${data.risk_level?.toUpperCase()} (${data.risk_score}/100)`, 'fraud');
  }
}

// ── Btn loading state helpers ─────────────────────────────────────────────────
function _btnLoading(prefix, isLoading) {
  const btn     = document.getElementById(`${prefix}PayBtn`);
  const spinner = document.getElementById(`${prefix}Spinner`);
  const txt     = document.getElementById(`${prefix}PayBtnTxt`);
  if (btn)     btn.disabled        = isLoading;
  if (spinner) spinner.classList.toggle('hidden', !isLoading);
  if (txt)     txt.style.opacity   = isLoading ? '.4' : '1';
}

function _setAlert(elId, msg, type) {
  const el = document.getElementById(elId);
  if (!el) return;
  el.className  = `alert-box ${type}`;
  el.textContent = msg;
  el.style.display = msg ? 'block' : 'none';
}

// ════════════════════════════════════════════════════
// 1. SEND TO MOBILE
// ════════════════════════════════════════════════════
let _mpLookupTimer = null;

async function mpLookup(mobile) {
  clearTimeout(_mpLookupTimer);
  if (!mobile || mobile.length < 10) {
    document.getElementById('mpReceiverCard').classList.add('hidden');
    return;
  }
  _mpLookupTimer = setTimeout(async () => {
    try {
      const res  = await fetch(`/api/contacts/${encodeURIComponent(accountNumber)}?mobile=${mobile}`);
      const data = await res.json();
      if (res.ok) {
        document.getElementById('mpReceiverName').textContent   = data.name || `User ${mobile.slice(-4)}`;
        document.getElementById('mpReceiverMobile').textContent = data.mobile || mobile;
        document.getElementById('mpAvatar').textContent         = (data.name || 'U').charAt(0).toUpperCase();
        const tagEl = document.getElementById('mpReceiverTag');
        if (data.found) {
          tagEl.textContent = '✅ Registered';
          tagEl.style.color = 'var(--accent-green)';
        } else {
          tagEl.textContent = '⚠ New Receiver';
          tagEl.style.color = 'var(--accent-amber)';
        }
        document.getElementById('mpReceiverCard').classList.remove('hidden');
      }
    } catch (e) { /* silent */ }
  }, 500);
}

async function submitMobilePay() {
  const mobile = document.getElementById('mp_mobile').value.trim();
  const amount = parseFloat(document.getElementById('mp_amount').value);
  const pin    = document.getElementById('mp_pin').value.trim();
  const rName  = document.getElementById('mpReceiverName').textContent.trim();

  if (!mobile || mobile.length !== 10) return _setAlert('mpAlert', '❌ Enter a valid 10-digit mobile number.', 'error');
  if (!amount || amount <= 0)           return _setAlert('mpAlert', '❌ Enter a valid amount.', 'error');
  if (!pin || pin.length !== 4)         return _setAlert('mpAlert', '❌ Enter your 4-digit PIN.', 'error');

  _setAlert('mpAlert', '', '');
  _btnLoading('mp', true);
  document.getElementById('mpResultPane').style.display = 'none';

  try {
    const res  = await fetch('/api/pay/mobile', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sender_account:  accountNumber,
        receiver_mobile: mobile,
        amount,
        pin,
        receiver_name: (rName !== '—' && rName) ? rName : '',
      }),
    });
    const data = await res.json();

    if (res.ok) {
      _showPayResult('mp', data,
        `₹${formatAmount(amount)} → ${esc(data.receiver_name)} (${esc(data.receiver_mobile)})`,
        [
          ['Receiver', esc(data.receiver_name)],
          ['Mobile', esc(data.receiver_mobile)],
          ['UPI', esc(data.receiver_upi)],
          ['Amount', `₹${formatAmount(amount)}`],
          ['New Balance', `₹${formatAmount(data.balance)}`],
          ['TX ID', data.transaction_id?.slice(0, 8) + '…'],
        ]
      );
      showToast('💸 Payment Sent!', `₹${formatAmount(amount)} to ${data.receiver_name}`, 'success');
    } else {
      const msg = data.error || 'Payment failed.';
      _setAlert('mpAlert', `❌ ${msg}`, 'error');
      if (data.locked) showToast('🔒 PIN Locked', msg, 'error');
    }
  } catch (e) {
    _setAlert('mpAlert', '❌ Network error. Is the server running?', 'error');
  } finally {
    _btnLoading('mp', false);
  }
}

// ════════════════════════════════════════════════════
// 2. PAY BILLS
// ════════════════════════════════════════════════════
async function submitBillPay() {
  const billType = document.getElementById('bill_type').value;
  const consumer = document.getElementById('bill_consumer').value.trim();
  const amount   = parseFloat(document.getElementById('bill_amount').value);
  const pin      = document.getElementById('bill_pin').value.trim();

  if (!billType)                return _setAlert('billAlert', '❌ Please select a bill type.', 'error');
  if (!consumer)                return _setAlert('billAlert', '❌ Enter the consumer/account number.', 'error');
  if (!amount || amount <= 0)   return _setAlert('billAlert', '❌ Enter a valid amount.', 'error');
  if (!pin || pin.length !== 4) return _setAlert('billAlert', '❌ Enter your 4-digit PIN.', 'error');

  _setAlert('billAlert', '', '');
  _btnLoading('bill', true);
  document.getElementById('billResultPane').style.display = 'none';

  try {
    const res  = await fetch('/api/pay/bills', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sender_account:  accountNumber,
        bill_type:       billType,
        consumer_number: consumer,
        amount,
        pin,
      }),
    });
    const data = await res.json();

    if (res.ok) {
      _showPayResult('bill', data,
        `₹${formatAmount(amount)} → ${esc(data.biller_name)}`,
        [
          ['Bill Type', billType.toUpperCase()],
          ['Biller', esc(data.biller_name)],
          ['Consumer #', esc(consumer)],
          ['Amount', `₹${formatAmount(amount)}`],
          ['New Balance', `₹${formatAmount(data.balance)}`],
          ['TX ID', data.transaction_id?.slice(0, 8) + '…'],
        ]
      );
      showToast('📑 Bill Paid!', `₹${formatAmount(amount)} for ${billType}`, 'success');
    } else {
      _setAlert('billAlert', `❌ ${data.error || 'Payment failed.'}`, 'error');
    }
  } catch (e) {
    _setAlert('billAlert', '❌ Network error. Is the server running?', 'error');
  } finally {
    _btnLoading('bill', false);
  }
}

// ════════════════════════════════════════════════════
// 3. BANK TRANSFER
// ════════════════════════════════════════════════════
const IFSC_BANK_NAMES = {
  SBIN:'State Bank of India', HDFC:'HDFC Bank', ICIC:'ICICI Bank',
  UTIB:'Axis Bank', KKBK:'Kotak Mahindra Bank', PUNB:'Punjab National Bank',
  BARB:'Bank of Baroda', UBIN:'Union Bank of India', CNRB:'Canara Bank',
  IOBA:'Indian Overseas Bank', IDBI:'IDBI Bank', YESB:'Yes Bank',
  INDB:'IndusInd Bank', FDRL:'Federal Bank', KARB:'Karnataka Bank',
};

function btLookupIfsc(val) {
  const el = document.getElementById('btBankName');
  if (!el) return;
  if (val.length >= 4) {
    const bank = IFSC_BANK_NAMES[val.slice(0, 4)];
    el.textContent = bank ? `🏦 ${bank}` : (val.length === 11 ? '⚠ Unknown bank prefix' : '');
    el.style.color = bank ? 'var(--accent-green)' : 'var(--accent-amber)';
  } else {
    el.textContent = '';
  }
}

async function submitBankTransfer() {
  const account  = document.getElementById('bt_account').value.trim();
  const ifsc     = document.getElementById('bt_ifsc').value.trim().toUpperCase();
  const rName    = document.getElementById('bt_receiver_name').value.trim();
  const amount   = parseFloat(document.getElementById('bt_amount').value);
  const pin      = document.getElementById('bt_pin').value.trim();

  if (!account)                 return _setAlert('btAlert', '❌ Enter receiver account number.', 'error');
  if (ifsc.length !== 11)       return _setAlert('btAlert', '❌ IFSC must be 11 characters (e.g. SBIN0001234).', 'error');
  if (!amount || amount <= 0)   return _setAlert('btAlert', '❌ Enter a valid amount.', 'error');
  if (!pin || pin.length !== 4) return _setAlert('btAlert', '❌ Enter your 4-digit PIN.', 'error');

  _setAlert('btAlert', '', '');
  _btnLoading('bt', true);
  document.getElementById('btResultPane').style.display = 'none';

  try {
    const res  = await fetch('/api/pay/bank-transfer', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sender_account:   accountNumber,
        receiver_account: account,
        ifsc_code:        ifsc,
        receiver_name:    rName || '',
        amount,
        pin,
      }),
    });
    const data = await res.json();

    if (res.ok) {
      _showPayResult('bt', data,
        `₹${formatAmount(amount)} → ${esc(data.receiver_name)} (${esc(data.bank_name)})`,
        [
          ['Receiver', esc(data.receiver_name)],
          ['Account', maskAcct(data.receiver_account)],
          ['IFSC', esc(ifsc)],
          ['Bank', esc(data.bank_name)],
          ['Amount', `₹${formatAmount(amount)}`],
          ['New Balance', `₹${formatAmount(data.balance)}`],
        ]
      );
      showToast('🏦 Transfer Initiated!', `₹${formatAmount(amount)} → ${data.bank_name}`, 'success');
    } else {
      _setAlert('btAlert', `❌ ${data.error || 'Transfer failed.'}`, 'error');
    }
  } catch (e) {
    _setAlert('btAlert', '❌ Network error. Is the server running?', 'error');
  } finally {
    _btnLoading('bt', false);
  }
}


// ════════════════════════════════════════════════════
// CHANGE UPI PIN MODAL LOGIC
// ════════════════════════════════════════════════════
const cpnState = {
  step: 1,       // 1=Current, 2=New, 3=Confirm, 4=Success
  current: '',
  newPin: '',
  confirm: '',
  isLocked: false
};

function openChangePinModal() {
  const overlay = document.getElementById('changePinOverlay');
  if (!overlay) return;
  overlay.style.display = 'flex';
  // Small delay for CSS animation to trigger
  requestAnimationFrame(() => overlay.classList.add('active'));
  
  _resetCpnState();
}

function closeChangePinModal() {
  const overlay = document.getElementById('changePinOverlay');
  if (overlay) {
    overlay.classList.remove('active');
    setTimeout(() => {
      overlay.style.display = 'none';
      _resetCpnState();
    }, 400); // match CSS fade out
  }
}

function _resetCpnState() {
  cpnState.step     = 1;
  cpnState.current  = '';
  cpnState.newPin   = '';
  cpnState.confirm  = '';
  cpnState.isLocked = false;
  
  // Hide all steps, show step 1
  document.getElementById('cpnStep1').style.display = 'block';
  document.getElementById('cpnStep2').style.display = 'none';
  document.getElementById('cpnStep3').style.display = 'none';
  document.getElementById('cpnSuccess').style.display = 'none';
  
  // Show/enable keypad & cancel
  document.getElementById('cpnKeypad').style.display = 'grid';
  document.getElementById('cpnKeypad').classList.remove('disabled');
  document.getElementById('cpnCancelLink').style.display = 'inline-block';
  
  // Hide attempts badge
  const attemptsBadge = document.getElementById('cpnAttemptsBadge');
  if(attemptsBadge) attemptsBadge.style.display = 'none';

  // Reset hints and dots
  _setCpnHint(1, 'Enter your current PIN', '');
  _setCpnHint(2, 'Enter your new PIN', '');
  _setCpnHint(3, 'Re-enter your new PIN', '');
  _updateCpnDots(1, 0);
  _updateCpnDots(2, 0);
  _updateCpnDots(3, 0);
}

function cpnKey(val, el) {
  if (cpnState.isLocked || cpnState.step > 3) return;
  
  // Ripple effect
  if (el) {
    const ripple = document.createElement('div');
    ripple.className = 'cpn-key-ripple';
    ripple.style.width = el.offsetWidth + 'px';
    ripple.style.height = el.offsetHeight + 'px';
    ripple.style.left = '0';
    ripple.style.top = '0';
    el.appendChild(ripple);
    setTimeout(() => ripple.remove(), 500);
  }

  const s = cpnState.step;
  let target = s === 1 ? 'current' : (s === 2 ? 'newPin' : 'confirm');
  
  if (cpnState[target].length < 4) {
    cpnState[target] += val;
    _updateCpnDots(s, cpnState[target].length);
    _setCpnHint(s, '', '');
  }

  if (cpnState[target].length === 4) {
    _handleCpnStepComplete();
  }
}

function cpnBackspace(el) {
  if (cpnState.isLocked || cpnState.step > 3) return;
  
  const s = cpnState.step;
  let target = s === 1 ? 'current' : (s === 2 ? 'newPin' : 'confirm');
  
  if (cpnState[target].length > 0) {
    cpnState[target] = cpnState[target].slice(0, -1);
    _updateCpnDots(s, cpnState[target].length);
    _setCpnHint(s, '', '');
  }
}

function _updateCpnDots(step, len) {
  for (let i = 0; i < 4; i++) {
    const d = document.getElementById(`cpd${step}-${i}`);
    if (!d) continue;
    d.className = 'cpn-dot'; 
    if (i < len) d.classList.add('filled');
  }
}

function _setCpnHint(step, msg, type) {
  const hint = document.getElementById(`cpnHint${step}`);
  if (!hint) return;
  hint.className = `cpn-hint ${type}`;
  hint.textContent = msg;
}

function _shakeCpnCard() {
  const c = document.getElementById('cpnCard');
  if (c) {
    c.classList.remove('shake');
    void c.offsetWidth; // trig reflow
    c.classList.add('shake');
  }
  if (navigator.vibrate) navigator.vibrate([40, 60, 40]);
}

function _switchCpnStep(from, to) {
  document.getElementById(`cpnStep${from}`).style.display = 'none';
  const next = document.getElementById(`cpnStep${to}`);
  next.style.display = 'block';
  next.style.animation = 'none';
  void next.offsetWidth;
  next.style.animation = 'cpnSlideIn 0.38s cubic-bezier(0.22, 1, 0.36, 1) both';
  cpnState.step = to;
}

async function _handleCpnStepComplete() {
  cpnState.isLocked = true;
  document.getElementById('cpnKeypad').classList.add('disabled');

  if (cpnState.step === 1) {
    setTimeout(() => {
      _switchCpnStep(1, 2);
      cpnState.isLocked = false;
      document.getElementById('cpnKeypad').classList.remove('disabled');
    }, 200);
  } 
  else if (cpnState.step === 2) {
    setTimeout(() => {
      _switchCpnStep(2, 3);
      cpnState.isLocked = false;
      document.getElementById('cpnKeypad').classList.remove('disabled');
    }, 200);
  }
  else if (cpnState.step === 3) {
    // Validate Match immediately
    if (cpnState.newPin !== cpnState.confirm) {
      _shakeCpnCard();
      _setCpnHint(3, 'PINs do not match. Try again.', 'error');
      
      setTimeout(() => {
        // Mark dots error visually
        for(let i=0;i<4;i++) {
          const d = document.getElementById(`cpd3-${i}`);
          if(d) { d.classList.remove('filled'); d.classList.add('error'); }
        }
      }, 50);

      setTimeout(() => {
        cpnState.confirm = '';
        _updateCpnDots(3, 0);
        cpnState.isLocked = false;
        document.getElementById('cpnKeypad').classList.remove('disabled');
      }, 800);
      return;
    }

    // Call Backend API
    _setCpnHint(3, 'Securing your new PIN...', 'warn');
    try {
      const res = await fetch(`/api/user/${encodeURIComponent(accountNumber)}/change-pin`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          current_pin: cpnState.current,
          new_pin: cpnState.newPin
        })
      });
      const data = await res.json();
      
      if (res.ok) {
        // Success Step 4
        document.getElementById('cpnStep3').style.display = 'none';
        document.getElementById('cpnKeypad').style.display = 'none';
        document.getElementById('cpnCancelLink').style.display = 'none';
        document.getElementById('cpnAttemptsBadge').style.display = 'none';
        
        document.getElementById('cpnCard').classList.add('success-glow');
        document.getElementById('cpnSuccess').style.display = 'block';
        showToast('🔐 PIN Updated!', 'Your new UPI PIN is securely saved.', 'success');
        
        setTimeout(() => closeChangePinModal(), 2800);

      } else {
        // Handle Error
        _shakeCpnCard();
        
        if (data.incorrect_pin) {
          _switchCpnStep(3, 1);
          cpnState.current = ''; cpnState.newPin = ''; cpnState.confirm = '';
          _updateCpnDots(1, 0); _updateCpnDots(2, 0); _updateCpnDots(3, 0);
          
          _setCpnHint(1, data.error, 'error');
          for(let i=0;i<4;i++) {
            const d = document.getElementById(`cpd1-${i}`);
            if(d) d.className='cpn-dot error';
          }
          
          if (data.attempts_remaining !== undefined) {
            const ab = document.getElementById('cpnAttemptsBadge');
            ab.style.display = 'inline-block';
            ab.className = 'cpn-attempts';
            ab.textContent = `${data.attempts_remaining} Attempts Remaining`;
          }
        } else if (data.same_pin) {
          _switchCpnStep(3, 2);
          cpnState.newPin = ''; cpnState.confirm = '';
          _updateCpnDots(2, 0); _updateCpnDots(3, 0);
          _setCpnHint(2, data.error, 'error');
        } else if (data.locked) {
          _switchCpnStep(3, 1);
          _setCpnHint(1, 'Account Locked', 'error');
          cpnState.current = ''; cpnState.newPin = ''; cpnState.confirm = '';
          _updateCpnDots(1, 0); _updateCpnDots(2, 0); _updateCpnDots(3, 0);
          for(let i=0;i<4;i++) {
            const d = document.getElementById(`cpd1-${i}`);
            if(d) d.className='cpn-dot error';
          }
          
          const ab = document.getElementById('cpnAttemptsBadge');
          ab.style.display = 'inline-block';
          ab.className = 'cpn-attempts locked-badge';
          ab.textContent = `Locked. Try again in ${Math.ceil((data.retry_after||300)/60)} mins`;
        } else {
          _setCpnHint(3, data.error, 'error');
        }

        setTimeout(() => {
          if (!data.locked) {
            cpnState.isLocked = false;
            document.getElementById('cpnKeypad').classList.remove('disabled');
          }
        }, 800);
      }
    } catch (e) {
      _shakeCpnCard();
      _setCpnHint(3, 'Network error. Try again.', 'error');
      setTimeout(() => {
        cpnState.isLocked = false;
        document.getElementById('cpnKeypad').classList.remove('disabled');
      }, 800);
    }
  }
}

// Support hardware keyboard typing for Change PIN Modal
document.addEventListener('keydown', (e) => {
  const overlay = document.getElementById('changePinOverlay');
  if (overlay && overlay.classList.contains('active')) {
    if (e.key >= '0' && e.key <= '9') {
      const btn = Array.from(document.querySelectorAll('.cpn-key'))
                  .find(el => el.textContent.includes(e.key));
      cpnKey(e.key, btn);
    } else if (e.key === 'Backspace' || e.key === 'Delete') {
      cpnBackspace();
    }
  }
});


