const $ = id => document.getElementById(id);
const esc = x => String(x ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const rs = paise => '₹' + (Number(paise || 0) / 100).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const sum = (arr, key) => (arr || []).reduce((n, x) => n + Number(x[key] || 0), 0);

const I18N = {
  en: {
    Dashboard: 'Dashboard', Alerts: 'Alerts', Billing: 'Point of Sale', Products: 'Products', Inventory: 'Inventory',
    'Smart Stock': 'Smart Stock', 'Wastage Intelligence': 'Wastage Intelligence', Suppliers: 'Suppliers & PO',
    'Returns & Warranty': 'Returns & Warranty', 'Digital Khata': 'Digital Khata', Reports: 'Reports',
    Settings: 'Settings', Transactions: 'Transactions',
    copilotTitle: 'EasyRetail Copilot', copilotPlaceholder: 'Ask profit, alerts, reorder, khata, cut...'
  },
  hi: {
    Dashboard: 'डैशबोर्ड', Alerts: 'अलर्ट सेक्शन', Billing: 'बिलिंग (POS)', Products: 'प्रोडक्ट्स', Inventory: 'इन्वेंटरी',
    'Smart Stock': 'स्मार्ट स्टॉक', 'Wastage Intelligence': 'वेस्टेज इंटेलिजेंस', Suppliers: 'सप्लायर व खरीद',
    'Returns & Warranty': 'रिटर्न व वारंटी', 'Digital Khata': 'डिजिटल खाता', Reports: 'रिपोर्ट्स',
    Settings: 'सेटिंग्स', Transactions: 'लेन-देन',
    copilotTitle: 'EasyRetail सहायक', copilotPlaceholder: 'मुनाफा, अलर्ट, रीऑर्डर, उधार पूछें...'
  },
  kn: {
    Dashboard: 'ಡ್ಯಾಶ್‌ಬೋರ್ಡ್', Alerts: 'ಎಚ್ಚರಿಕೆಗಳು', Billing: 'ಬಿಲ್ಲಿಂಗ್ (POS)', Products: 'ಉತ್ಪನ್ನಗಳು', Inventory: 'ದಾಸ್ತಾನು',
    'Smart Stock': 'ಸ್ಮಾರ್ಟ್ ಸ್ಟಾಕ್', 'Wastage Intelligence': 'ವ್ಯರ್ಥ ನಿಯಂತ್ರಣ', Suppliers: 'ವಿತರಕರು ಮತ್ತು ಖರೀದಿ',
    'Returns & Warranty': 'ರಿಟರ್ನ್ ಮತ್ತು ವಾರಂಟಿ', 'Digital Khata': 'ಡಿಜಿಟಲ್ ಖಾತಾ', Reports: 'ವರದಿಗಳು',
    Settings: 'ಸೆಟ್ಟಿಂಗ್‌ಗಳು', Transactions: 'ವಹಿವಾಟುಗಳು',
    copilotTitle: 'EasyRetail ಸಹಾಯಕ', copilotPlaceholder: 'ಲಾಭ, ಎಚ್ಚರಿಕೆ, ರೀಆರ್ಡರ್, ಬಾಕಿ ಕೇಳಿ...'
  }
};

let S = null;
let CFG = null;
let page = 'Dashboard';
let cart = {}; // { productId: { qty, serial_no, discount } }
let editProd = null;
let lang = localStorage.getItem('er_lang') || 'en';
let chatOpen = false;
let chatMsgs = [];
let voiceSpeak = false;
let authTab = 'login';
let previewBiz = 'Medical';
let pipePreviews = {};
let chartRange = 'weekly';
let posCategory = 'All';
let alertFilter = 'All';
let clientTxId = 'tx-' + Math.random().toString(36).slice(2) + '-' + Date.now();
let draftPoPrefill = null;
let checkoutBusy = false;

function tLabel(key) {
  return (I18N[lang] && I18N[lang][key]) || key;
}

function toast(text, isErr = false) {
  const el = document.createElement('div');
  el.className = 'toast' + (isErr ? ' err' : '');
  el.textContent = text;
  $('toast-root').appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

async function api(path, data) {
  const opts = data === undefined ? {} : {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data)
  };
  const r = await fetch('/api/' + path, opts);
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || 'Request failed');
  return j;
}

function formObj(form) {
  return Object.fromEntries(new FormData(form).entries());
}

function closeModal() { $('modal-root').innerHTML = ''; }
function showModal(html) {
  $('modal-root').innerHTML = `<div class="modal-backdrop" onclick="if(event.target===this)closeModal()"><div class="modal-box">${html}</div></div>`;
}

function renderTable(headers, rows, emptyMsg = 'No records yet.') {
  const body = rows.length
    ? rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')
    : `<tr><td colspan="${headers.length}" class="muted">${esc(emptyMsg)}</td></tr>`;
  return `<div class="scroll"><table><thead><tr>${headers.map(h => `<th>${h}</th>`).join('')}</tr></thead><tbody>${body}</tbody></table></div>`;
}

function renderBarChart(series) {
  if (!series || !series.length) return '<p class="muted">No chart data yet.</p>';
  const w = 560, h = 170, pad = 28;
  const maxVal = Math.max(100, ...series.map(d => Math.max(d.revenue, Math.abs(d.profit))));
  const bw = (w - pad * 2) / series.length;
  const step = series.length > 15 ? 4 : (series.length > 8 ? 2 : 1);
  const bars = series.map((d, i) => {
    const rh = Math.max(2, (d.revenue / maxVal) * (h - 46));
    const x = pad + i * bw + 3;
    const y = h - 22 - rh;
    const lbl = d.date.slice(5);
    return `<g>
      <title>${d.date}: Rev ${rs(d.revenue)}, Profit ${rs(d.profit)} (${d.bills} bills)</title>
      <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${Math.max(5, bw - 6).toFixed(1)}" height="${rh.toFixed(1)}" rx="4" fill="#0b7a62" opacity="0.88"/>
      ${i % step === 0 ? `<text x="${(x + (bw - 6) / 2).toFixed(1)}" y="${h - 6}" text-anchor="middle" font-size="9" fill="#5a726a">${lbl}</text>` : ''}
    </g>`;
  }).join('');
  return `<svg viewBox="0 0 ${w} ${h}" style="width:100%;height:auto;display:block">
    <line x1="${pad}" y1="${h - 22}" x2="${w - 10}" y2="${h - 22}" stroke="#dce6e2" stroke-width="1"/>
    ${bars}
  </svg>`;
}

function generateQRMatrixSvg(payloadText) {
  let hash = 2166136261;
  for (let i = 0; i < payloadText.length; i++) {
    hash ^= payloadText.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  const size = 21;
  let cells = '';
  const finder = (ox, oy) => {
    for (let y = 0; y < 7; y++) for (let x = 0; x < 7; x++) {
      const on = x === 0 || x === 6 || y === 0 || y === 6 || (x >= 2 && x <= 4 && y >= 2 && y <= 4);
      if (on) cells += `<rect x="${ox + x}" y="${oy + y}" width="1" height="1" fill="#112a24"/>`;
    }
  };
  finder(0, 0); finder(size - 7, 0); finder(0, size - 7);
  let seed = hash >>> 0;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const inFinder = (x < 8 && y < 8) || (x >= size - 8 && y < 8) || (x < 8 && y >= size - 8);
      if (inFinder) continue;
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      if ((seed >>> 29) & 1) cells += `<rect x="${x}" y="${y}" width="1" height="1" fill="#112a24"/>`;
    }
  }
  return `<svg viewBox="0 0 ${size} ${size}" width="130" height="130" style="background:#fff;padding:8px;border:1px solid #dce6e2;border-radius:10px">${cells}</svg>`;
}

/* ---------------- Landing & Auth ---------------- */
async function renderLanding() {
  if (!CFG) {
    try { CFG = (await api('config')).businesses; } catch { CFG = {}; }
  }
  $('copilot-root').innerHTML = '';
  const bizKeys = Object.keys(CFG);
  const cur = CFG[previewBiz] || Object.values(CFG)[0] || { label: previewBiz, fields: [], tagline: '', innovations: [] };

  $('app').innerHTML = `
  <div class="landing">
    <div class="landing-nav">
      <div class="brand-logo"><span class="brand-mark">E</span>EasyRetail</div>
      <span class="badge">Retail DNA Engine · Wastage Intelligence · Smart Stock</span>
    </div>
    <div class="landing-grid">
      <div class="hero-box">
        <div class="hero-pill">Adaptive POS &amp; Retail Intelligence Platform (10 Store Types)</div>
        <h1>One Platform. Every Retail Shop. Smarter Decisions.</h1>
        <p class="hero-sub">Built for Medical, Grocery, Plumbing, Electrical, Fabric, Electronics, Hardware, Cosmetics, Stationery &amp; Custom retail stores — adapting workflows, inventory rules, and loss prevention automatically.</p>
        <div class="biz-chips">
          ${bizKeys.map(k => `
            <button type="button" class="biz-chip ${previewBiz === k ? 'active' : ''}" onclick="previewBiz='${k}';renderLanding()">
              ${esc(k)}
              <small>${esc(CFG[k].fields.slice(0, 3).join(', '))}</small>
            </button>
          `).join('')}
        </div>
        <div class="preview-box">
          <div class="panel-head" style="margin-bottom:8px">
            <strong>Retail DNA Preview: ${esc(cur.label)}</strong>
            <span class="badge ok">${esc(previewBiz)} Mode</span>
          </div>
          <p class="muted" style="margin-bottom:10px">${esc(cur.tagline)}</p>
          <div class="row" style="gap:6px">
            ${(cur.fields || []).map(f => `<span class="badge info">Field: ${esc(f)}</span>`).join('')}
            ${(cur.innovations || []).map(i => `<span class="badge">${esc(i.replace(/_/g, ' '))}</span>`).join('')}
          </div>
        </div>
      </div>

      <div class="auth-card">
        <div class="tabs">
          <button type="button" class="${authTab === 'login' ? 'active' : ''}" onclick="authTab='login';renderLanding()">Sign In</button>
          <button type="button" class="${authTab === 'register' ? 'active' : ''}" onclick="authTab='register';renderLanding()">Register Shop</button>
          <button type="button" class="${authTab === 'reset' ? 'active' : ''}" onclick="authTab='reset';renderLanding()">Forgot Password</button>
        </div>
        ${authTab === 'login' ? `
          <h2>Welcome back</h2>
          <p class="muted">Sign in with your Admin or Cashier email from any device.</p>
          <form id="login-form">
            <label>Email address<input name="email" type="email" required placeholder="owner@shop.com" /></label>
            <label>Password<input name="password" type="password" required placeholder="Enter password" /></label>
            <button style="width:100%;margin-top:6px">Sign In to Workspace</button>
          </form>
        ` : authTab === 'register' ? `
          <h2>Create your shop workspace</h2>
          <p class="muted">Select your business type once — EasyRetail customises everything automatically.</p>
          <form id="reg-form">
            <div class="fields">
              <label>Shop name<input name="name" required placeholder="Sri Lakshmi Medicals" /></label>
              <label>Business type
                <select name="type">
                  ${bizKeys.map(k => `<option value="${esc(k)}" ${k === previewBiz ? 'selected' : ''}>${esc(CFG[k].label)}</option>`).join('')}
                </select>
              </label>
            </div>
            <div class="fields">
              <label>Owner name<input name="owner_name" placeholder="Owner full name" /></label>
              <label>Shop phone<input name="phone" type="tel" placeholder="9876543210" /></label>
            </div>
            <div class="fields">
              <label>Email<input name="email" type="email" required placeholder="shop@example.com" /></label>
              <label>Password (8+ chars)<input name="password" type="password" minlength="8" required /></label>
            </div>
            <div class="fields">
              <label>GSTIN (optional)<input name="gstin" placeholder="29ABCDE1234F1Z5" /></label>
              <label>UPI ID (for QR billing)<input name="upi_id" placeholder="shopname@upi" /></label>
            </div>
            <label style="display:flex;align-items:center;gap:8px;font-weight:500;cursor:pointer">
              <input type="checkbox" name="seed_demo" value="1" style="width:auto" checked />
              Pre-load realistic sample products, pieces/batches &amp; sales for instant testing
            </label>
            <button style="width:100%">Create Shop Account</button>
          </form>
        ` : `
          <h2>Reset Admin Password</h2>
          <p class="muted">Verify your registered Admin email and exact Shop Name to set a new password.</p>
          <form id="reset-form">
            <label>Registered Admin Email<input name="email" type="email" required /></label>
            <label>Exact Shop Name<input name="shop_name" required /></label>
            <label>New Password (8+ chars)<input name="new_password" type="password" minlength="8" required /></label>
            <button style="width:100%">Reset Password</button>
          </form>
        `}
      </div>
    </div>
  </div>`;

  if ($('login-form')) $('login-form').onsubmit = async e => {
    e.preventDefault();
    try { await api('login', formObj(e.target)); page = 'Dashboard'; await refresh(); }
    catch (err) { toast(err.message, true); }
  };
  if ($('reg-form')) $('reg-form').onsubmit = async e => {
    e.preventDefault();
    const d = formObj(e.target);
    d.seed_demo = !!e.target.seed_demo.checked;
    try { await api('register', d); toast('Shop workspace created! Please sign in.'); authTab = 'login'; renderLanding(); }
    catch (err) { toast(err.message, true); }
  };
  if ($('reset-form')) $('reset-form').onsubmit = async e => {
    e.preventDefault();
    try { await api('reset-password', formObj(e.target)); toast('Password updated. You can sign in now.'); authTab = 'login'; renderLanding(); }
    catch (err) { toast(err.message, true); }
  };
}

async function refresh() {
  S = await api('state');
  chatMsgs = (S.chat_history || []).map(m => {
    let payload = {};
    try { payload = JSON.parse(m.payload || '{}'); } catch {}
    return { role: m.role, message: m.message, cards: payload.cards || [], suggestions: payload.suggestions || [], action: payload.action || null };
  });
  renderApp();
}

function go(p) {
  page = p;
  editProd = null;
  renderApp();
}

function setLang(newLang) {
  lang = newLang;
  localStorage.setItem('er_lang', lang);
  renderApp();
}

async function logout() {
  await api('logout', {});
  S = null; cart = {}; chatOpen = false;
  renderLanding();
}

function renderApp() {
  const hasWastage = S.innovations.includes('wastage_intel') || S.innovations.includes('pipe_cut');
  const adminNav = [
    'Dashboard', 'Alerts', 'Billing', 'Products', 'Inventory', 'Smart Stock',
    ...(hasWastage ? ['Wastage Intelligence'] : []),
    'Suppliers', 'Returns & Warranty', 'Digital Khata', 'Reports', 'Settings'
  ];
  const cashierNav = ['Billing', 'Alerts', 'Transactions', 'Returns & Warranty'];
  const nav = S.role === 'Admin' ? adminNav : cashierNav;
  if (!nav.includes(page)) page = nav[0];

  const activeAlerts = (S.alerts || []).filter(a => !a.acknowledged);
  const lowStockCount = activeAlerts.filter(a => a.category === 'Stock').length;

  $('app').innerHTML = `
  <div class="shell">
    <aside>
      <div class="brand-logo"><span class="brand-mark">E</span>EasyRetail</div>
      <div class="shop-badge">
        <b>${esc(S.shop.name)}</b>
        <small>${esc(S.shop.label)} · ${esc(S.role)}</small>
      </div>
      <nav class="nav-list">
        ${nav.map(n => `
          <button type="button" class="nav-btn ${page === n ? 'active' : ''}" onclick="go('${n}')">
            <span>${esc(tLabel(n))}</span>
            ${n === 'Alerts' && activeAlerts.length > 0 ? `<span class="nav-pill">${activeAlerts.length}</span>` : ''}
            ${n === 'Smart Stock' && lowStockCount > 0 ? `<span class="nav-pill">${lowStockCount}</span>` : ''}
          </button>
        `).join('')}
      </nav>
      <div style="margin-top:16px;display:flex;flex-direction:column;gap:8px">
        ${S.role === 'Admin' && S.products.length === 0 ? `<button type="button" class="warn-btn sm" onclick="loadDemoData()">Load Sample Data</button>` : ''}
        <button type="button" class="secondary sm" style="background:rgba(255,255,255,0.1);color:#fff;border-color:rgba(255,255,255,0.2)" onclick="logout()">Sign Out (${esc(S.user.name)})</button>
      </div>
    </aside>
    <main>
      <div class="topbar">
        <div>
          <small class="muted">${esc(S.shop.tagline)}</small>
          <h1>${esc(tLabel(page))}</h1>
        </div>
        <div class="topbar-right">
          <button type="button" class="bell-btn" onclick="go('Alerts')" title="View Stock &amp; Operational Alerts">
            Alerts ${activeAlerts.length > 0 ? `<span class="bell-dot">${activeAlerts.length}</span>` : '<span class="badge ok">0</span>'}
          </button>
          <div class="lang-switch" title="Language for UI & AI Copilot">
            <button type="button" class="${lang === 'en' ? 'active' : ''}" onclick="setLang('en')">EN</button>
            <button type="button" class="${lang === 'hi' ? 'active' : ''}" onclick="setLang('hi')">हिन्दी</button>
            <button type="button" class="${lang === 'kn' ? 'active' : ''}" onclick="setLang('kn')">ಕನ್ನಡ</button>
          </div>
          <button type="button" class="secondary sm" onclick="toggleCopilot(true)">Ask Copilot</button>
        </div>
      </div>
      <div id="view"></div>
    </main>
  </div>`;

  views[page]();
  renderCopilot();
}

async function loadDemoData() {
  try { await api('seed-demo', {}); toast('Sample catalog, stock & transactions loaded!'); await refresh(); }
  catch (err) { toast(err.message, true); }
}

function draftPurchaseOrder(productId, recQty) {
  draftPoPrefill = { productId, recQty };
  go('Suppliers');
}

async function toggleAckAlert(key, isAcked) {
  try { await api('alerts/ack', { alert_key: key, unack: isAcked }); await refresh(); }
  catch (err) { toast(err.message, true); }
}

function renderBusinessSpecificWidget() {
  const expRep = S.insights.expiry || { expired: [], critical: [], warning: [], total_exposure: 0 };
  const wasteRep = S.insights.wastage || { reusable_remnants: [], month_scrap_length: 0, month_scrap_value: 0, reusable_value: 0 };
  const stkRep = S.insights.stock || { reorder: [], fast_movers: [] };

  if (S.type === 'Medical' || S.type === 'Cosmetics') {
    const rxCount = S.products.filter(p => p.prescription_req).length;
    return `<div class="panel">
      <div class="panel-head"><h3>${esc(S.type)} DNA: FEFO &amp; Expiry Loss Control</h3><span class="badge danger">Risk ${rs(expRep.total_exposure)}</span></div>
      <div class="kpi-grid" style="margin-bottom:10px">
        <div class="kpi danger"><small>Expired Blocked</small><strong>${expRep.expired.length}</strong><small>${rs(expRep.total_expired_value)}</small></div>
        <div class="kpi warn"><small>Expiring &lt;=30d</small><strong>${expRep.critical.length + expRep.warning.length}</strong><small>${rs(expRep.total_at_risk_value)}</small></div>
        <div class="kpi"><small>${S.type === 'Medical' ? 'Rx Medicines' : 'Active Batches'}</small><strong>${S.type === 'Medical' ? rxCount : S.batches.length}</strong><small>FEFO Auto-Select</small></div>
      </div>
      <button type="button" class="secondary sm" onclick="go('Smart Stock')">Inspect FEFO Batches &amp; Losses</button>
    </div>`;
  }

  if (['Plumbing', 'Electrical', 'Fabric', 'Hardware'].includes(S.type)) {
    return `<div class="panel">
      <div class="panel-head"><h3>${esc(S.type)} DNA: Wastage &amp; Remnant Reuse</h3><span class="badge ok">${wasteRep.reusable_remnants.length} Remnants Ready</span></div>
      <div class="kpi-grid" style="margin-bottom:10px">
        <div class="kpi ok"><small>Reusable Leftovers</small><strong>${rs(wasteRep.reusable_value)}</strong><small>${wasteRep.reusable_remnants.length} active piece(s)</small></div>
        <div class="kpi warn"><small>Month Scrap</small><strong>${wasteRep.month_scrap_length}m</strong><small>Loss ${rs(wasteRep.month_scrap_value)}</small></div>
        <div class="kpi"><small>Full ${esc(S.shop.piece_label)}s</small><strong>${wasteRep.full_pieces_count}</strong><small>Untouched stock</small></div>
      </div>
      <button type="button" class="secondary sm" onclick="go('Wastage Intelligence')">Open Cutting Simulator</button>
    </div>`;
  }

  if (S.type === 'Electronics') {
    const today = new Date().toISOString().slice(0, 10);
    const activeW = (S.warranties || []).filter(w => w.expiry_date >= today).length;
    return `<div class="panel">
      <div class="panel-head"><h3>Electronics DNA: Serial &amp; Warranty Coverage</h3><span class="badge ok">${activeW} Active</span></div>
      <p class="muted">Total registered serials: <b>${(S.warranties || []).length}</b> · Instant customer phone &amp; serial lookup enabled even without paper bills.</p>
      <button type="button" class="secondary sm" onclick="go('Returns & Warranty')">Open Warranty Assistant</button>
    </div>`;
  }

  return `<div class="panel">
    <div class="panel-head"><h3>${esc(S.type)} DNA: Demand Velocity &amp; Fast Movers</h3><span class="badge info">${stkRep.fast_movers.length} Fast Movers</span></div>
    ${renderTable(
      ['Fast Mover', 'Daily Demand', 'Stock Left'],
      (stkRep.fast_movers || []).slice(0, 4).map(f => [esc(f.name), `${f.daily_demand}/day`, `${f.qty} ${esc(f.unit)}`]),
      'Record sales to unlock demand velocity tracking.'
    )}
  </div>`;
}

/* ---------------- Views ---------------- */
const views = {
  Dashboard() {
    const today = new Date().toLocaleDateString('en-CA');
    const validSales = S.sales.filter(s => s.status !== 'Cancelled');
    const todaySales = validSales.filter(s => s.created.slice(0, 10) === today);
    const todayRev = sum(todaySales, 'total');
    const todayCost = sum(todaySales, 'cost');
    const todayExp = sum(S.expenses.filter(e => e.created.slice(0, 10) === today), 'amount');
    const todayProfit = todayRev - todayCost - todayExp;
    const invValue = S.products.reduce((n, p) => n + Math.round(Number(p.qty) * Number(p.cost || 0)), 0);
    const totalDue = sum(S.customers, 'balance');
    const health = S.insights.health || { score: 0, grade: 'N/A', breakdown: {}, tips: [] };
    const stkRep = S.insights.stock || { reorder: [] };
    const lowAlerts = (S.alerts || []).filter(a => !a.acknowledged && (a.category === 'Stock' || a.severity === 'critical'));
    const paySplit = S.insights.analytics?.payment_split || {};
    const totalPay = Math.max(1, Object.values(paySplit).reduce((a, b) => a + b, 0));
    const series = chartRange === 'monthly' ? (S.insights.analytics?.monthly_series || []) : (S.insights.analytics?.weekly_series || []);
    const ringColor = health.score >= 80 ? '#15803d' : health.score >= 60 ? '#d97706' : '#dc2626';
    const deg = Math.round((health.score / 100) * 360);

    $('view').innerHTML = `
      ${lowAlerts.length ? `
      <div class="alert-banner">
        <div class="panel-head" style="margin-bottom:8px">
          <h3 style="color:#991b1b;margin:0">Alert Section: ${lowAlerts.length} Urgent Low-Stock / Critical Alert(s)</h3>
          <button type="button" class="danger sm" onclick="go('Alerts')">View All Alerts (${(S.alerts || []).length})</button>
        </div>
        ${lowAlerts.slice(0, 4).map(a => `
          <div class="alert-item ${esc(a.severity)}" style="margin-bottom:6px">
            <div>
              <b>${esc(a.title)}</b><br/>
              <small class="muted">${esc(a.detail)}</small>
            </div>
            <div class="row" style="gap:6px">
              ${a.meta?.product_id ? `<button type="button" class="sm" onclick="draftPurchaseOrder(${a.meta.product_id}, ${a.meta.recommended_qty || 10})">Draft PO</button>` : `<button type="button" class="secondary sm" onclick="go('${esc(a.action_page)}')">${esc(a.action_label)}</button>`}
              <button type="button" class="ghost sm" onclick="toggleAckAlert('${esc(a.key)}', false)">Dismiss</button>
            </div>
          </div>
        `).join('')}
      </div>` : ''}

      <div class="kpi-grid">
        <div class="kpi ok"><small>Revenue Today</small><strong>${rs(todayRev)}</strong><small>${todaySales.length} of ${validSales.length} total bills</small></div>
        <div class="kpi"><small>Est. Profit Today</small><strong>${rs(todayProfit)}</strong><small>After COGS &amp; expenses</small></div>
        <div class="kpi"><small>Inventory Value</small><strong>${rs(invValue)}</strong><small>${S.products.length} active SKUs</small></div>
        <div class="kpi ${stkRep.reorder.length ? 'warn' : ''}"><small>Low Stock SKUs</small><strong>${stkRep.reorder.length}</strong><small>Smart Stock alerts</small></div>
        <div class="kpi ${totalDue > 0 ? 'warn' : ''}"><small>Digital Khata Due</small><strong>${rs(totalDue)}</strong><small>${S.customers.filter(c => c.balance > 0).length} customer(s)</small></div>
      </div>

      ${renderBusinessSpecificWidget()}

      <div class="grid-2">
        <div class="panel">
          <div class="panel-head">
            <h3>${chartRange === 'monthly' ? 'Monthly (30-Day)' : 'Weekly (7-Day)'} Sales Graph</h3>
            <div class="lang-switch">
              <button type="button" class="${chartRange === 'weekly' ? 'active' : ''}" onclick="chartRange='weekly';views.Dashboard()">7D</button>
              <button type="button" class="${chartRange === 'monthly' ? 'active' : ''}" onclick="chartRange='monthly';views.Dashboard()">30D</button>
            </div>
          </div>
          ${renderBarChart(series)}
        </div>

        <div class="panel">
          <div class="panel-head">
            <h3>Business Health &amp; Payment Distribution</h3>
            <span class="badge ${health.score >= 70 ? 'ok' : 'warn'}">${health.score}/100 · ${esc(health.grade)}</span>
          </div>
          <div class="health-wrap" style="margin-bottom:14px">
            <div class="score-ring" style="background:conic-gradient(${ringColor} ${deg}deg, #e2ece8 0deg)">
              <div class="score-inner"><span>${health.score}</span><small style="font-size:10px">/100</small></div>
            </div>
            <div style="flex:1;min-width:180px">
              ${Object.entries(paySplit).map(([m, val]) => `
                <div style="margin-bottom:5px">
                  <div style="display:flex;justify-content:space-between;font-size:12px"><span>${esc(m)}</span><b>${rs(val)} (${Math.round((val / totalPay) * 100)}%)</b></div>
                  <div style="height:6px;background:#e2ece8;border-radius:99px"><div style="height:100%;width:${(val / totalPay) * 100}%;background:#0b7a62;border-radius:99px"></div></div>
                </div>
              `).join('')}
            </div>
          </div>
        </div>
      </div>

      <div class="grid-2">
        <div class="panel">
          <div class="panel-head">
            <h3>Top-Selling Products</h3>
            <button type="button" class="secondary sm" onclick="go('Smart Stock')">Smart Stock</button>
          </div>
          ${renderTable(
            ['Product', 'Units Sold', 'Revenue'],
            (S.insights.analytics?.top_products || []).map(p => [esc(p.name), p.qty, `<b>${rs(p.revenue)}</b>`])
          )}
        </div>

        <div class="panel">
          <div class="panel-head">
            <h3>Recent Transactions</h3>
            <button type="button" class="sm" onclick="go('Billing')">+ New Bill</button>
          </div>
          ${renderTable(
            ['Invoice', 'Time', 'Payment', 'Total', 'Receipt'],
            S.sales.slice(0, 6).map(s => [
              `#${s.id} <small class="muted">${esc(s.status || '')}</small>`,
              esc(s.created.replace('T', ' ').slice(0, 16)),
              `<span class="badge">${esc(s.payment)}</span>`,
              `<b>${rs(s.total)}</b>`,
              `<button type="button" class="secondary sm" onclick="viewReceipt(${s.id})">View</button>`
            ])
          )}
        </div>
      </div>`;
  },

  Alerts() {
    const allAlerts = S.alerts || [];
    const cats = ['All', 'Stock', 'Expiry', 'Khata', 'Wastage', 'Dead Stock'];
    const filtered = alertFilter === 'All' ? allAlerts : allAlerts.filter(a => a.category === alertFilter);
    const activeCnt = allAlerts.filter(a => !a.acknowledged).length;

    $('view').innerHTML = `
      <div class="kpi-grid">
        <div class="kpi danger"><small>Critical Alerts</small><strong>${allAlerts.filter(a => a.severity === 'critical' && !a.acknowledged).length}</strong><small>Immediate action</small></div>
        <div class="kpi warn"><small>Low-Stock Alerts</small><strong>${allAlerts.filter(a => a.category === 'Stock' && !a.acknowledged).length}</strong><small>Reorder triggers</small></div>
        <div class="kpi"><small>Unread / Active</small><strong>${activeCnt}</strong><small>Of ${allAlerts.length} total</small></div>
      </div>

      <div class="panel">
        <div class="panel-head">
          <h3>Live Operational &amp; Low-Stock Alert Center</h3>
          <div class="cat-pills" style="margin-top:0">
            ${cats.map(c => `<button type="button" class="cat-pill ${alertFilter === c ? 'active' : ''}" onclick="alertFilter='${c}';views.Alerts()">${esc(c)}</button>`).join('')}
          </div>
        </div>
        ${filtered.length ? filtered.map(a => `
          <div class="alert-item ${esc(a.severity)} ${a.acknowledged ? 'acked' : ''}">
            <div style="flex:1;min-width:220px">
              <div class="row" style="gap:8px;margin-bottom:4px">
                <span class="badge ${a.severity === 'critical' ? 'danger' : (a.severity === 'warning' ? 'warn' : 'info')}">${esc(a.category.toUpperCase())}</span>
                <b>${esc(a.title)}</b>
              </div>
              <small class="muted">${esc(a.detail)}</small>
            </div>
            <div class="row" style="gap:6px">
              ${a.meta?.product_id && S.role === 'Admin'
                ? `<button type="button" class="sm" onclick="draftPurchaseOrder(${a.meta.product_id}, ${a.meta.recommended_qty || 10})">Draft PO</button>`
                : `<button type="button" class="secondary sm" onclick="go('${esc(a.action_page)}')">${esc(a.action_label)}</button>`}
              <button type="button" class="ghost sm" onclick="toggleAckAlert('${esc(a.key)}', ${!!a.acknowledged})">${a.acknowledged ? 'Restore' : 'Acknowledge'}</button>
            </div>
          </div>
        `).join('') : '<p class="muted">No alerts in this category — everything looks healthy!</p>'}
      </div>`;
  },

  Billing() {
    const isElec = S.type === 'Electronics' || S.type === 'Hardware';
    const cats = ['All', ...new Set(S.products.map(p => p.category || 'General'))];

    $('view').innerHTML = `
      <div class="grid-pos">
        <div class="panel no-print">
          <div class="panel-head">
            <h3>Point of Sale · ${esc(S.shop.label)}</h3>
            <button type="button" class="secondary sm" onclick="openBarcodeScanner()">Simulate Barcode Scan</button>
          </div>
          <input id="pos-search" placeholder="Scan barcode / type SKU or product name &amp; press Enter..." oninput="renderPosGrid()" onkeydown="if(event.key==='Enter'){event.preventDefault();quickBarcodeAdd()}" autofocus />
          <div class="cat-pills">
            ${cats.map(c => `<button type="button" class="cat-pill ${posCategory === c ? 'active' : ''}" onclick="posCategory='${esc(c)}';renderPosGrid();this.parentElement.querySelectorAll('.cat-pill').forEach(b=>b.classList.toggle('active',b.textContent==='${esc(c)}'))">${esc(c)}</button>`).join('')}
          </div>
          <div id="pos-grid" class="pos-grid"></div>
        </div>

        <div class="panel">
          <div class="panel-head">
            <h3>Current Bill</h3>
            <button type="button" class="ghost sm" onclick="cart={};pipePreviews={};renderPosCart()">Clear</button>
          </div>
          <div id="pos-cart"></div>
          <form id="checkout-form" style="margin-top:14px">
            <div class="fields">
              <label>Bill Discount (₹)<input name="discount" id="pos-discount" type="number" step="any" min="0" value="0" oninput="updatePayPanel()" /></label>
              <label>Payment Mode
                <select name="payment" id="pos-payment" onchange="updatePayPanel()">
                  <option value="Cash">Cash</option>
                  <option value="UPI">UPI (QR)</option>
                  <option value="Card">Card</option>
                  <option value="Split">Split (Cash/UPI + Khata Credit)</option>
                  <option value="Credit">Full Credit (Digital Khata)</option>
                </select>
              </label>
            </div>
            <div class="fields">
              <label>Customer (required for Credit / Split)
                <select name="customer" id="pos-customer">
                  <option value="">Walk-in Customer</option>
                  ${S.customers.map(c => `<option value="${c.id}">${esc(c.name)} (${esc(c.phone)}) · Due ${rs(c.balance)}</option>`).join('')}
                </select>
              </label>
              ${isElec ? `<label>Walk-in Phone (Warranty)<input name="customer_phone" type="tel" placeholder="9876543210" /></label>` : `<label>Bill Notes<input name="notes" placeholder="Optional note" /></label>`}
            </div>
            <div id="pay-extra" style="margin:10px 0"></div>
            <button id="checkout-btn" style="width:100%;padding:12px;font-size:15px">Complete Sale &amp; Generate Receipt</button>
          </form>
        </div>
      </div>`;

    renderPosGrid();
    renderPosCart();

    $('checkout-form').onsubmit = async e => {
      e.preventDefault();
      if (checkoutBusy) return;
      const items = Object.entries(cart).map(([id, item]) => ({
        id: Number(id), qty: Number(item.qty), discount: Number(item.discount || 0), serial_no: item.serial_no || ''
      }));
      if (!items.length) return toast('Add at least one product to the bill', true);
      const d = formObj(e.target);
      const btn = $('checkout-btn');
      checkoutBusy = true;
      btn.disabled = true;
      btn.textContent = 'Processing Checkout...';
      try {
        const res = await api('sale', { ...d, items, client_tx_id: clientTxId });
        cart = {};
        pipePreviews = {};
        clientTxId = 'tx-' + Math.random().toString(36).slice(2) + '-' + Date.now();
        S = await api('state');
        toast('Sale #' + res.id + ' completed!');
        viewReceipt(res.id, res.pipe_cut_notes);
      } catch (err) {
        toast(err.message, true);
      } finally {
        checkoutBusy = false;
        if ($('checkout-btn')) {
          $('checkout-btn').disabled = false;
          $('checkout-btn').textContent = 'Complete Sale & Generate Receipt';
        }
      }
    };
  },

  Products() {
    const p = editProd || {};
    const a = JSON.parse(p.attrs || '{}');
    const isLengthBiz = ['Plumbing', 'Hardware', 'Electrical', 'Fabric'].includes(S.type);
    const isBatchBiz = ['Medical', 'Grocery', 'Cosmetics'].includes(S.type);

    $('view').innerHTML = `
      <div class="panel">
        <div class="panel-head">
          <h3>${editProd ? 'Edit Product' : 'Add Product'} · ${esc(S.shop.label)}</h3>
          ${editProd ? `<button type="button" class="secondary sm" onclick="editProd=null;views.Products()">Cancel Edit</button>` : ''}
        </div>
        <form id="prod-form">
          <div class="fields">
            <label>Product name<input name="name" required value="${esc(p.name || '')}" /></label>
            <label>SKU / Barcode<input name="sku" required value="${esc(p.sku || '')}" /></label>
            <label>Category<select name="category">${S.categories.map(c => `<option ${p.category === c ? 'selected' : ''}>${esc(c)}</option>`).join('')}</select></label>
            <label>Brand<input name="brand" value="${esc(p.brand || '')}" /></label>
            <label>Selling price (₹)<input name="price" type="number" step="any" min="0" required value="${p.price != null ? p.price / 100 : ''}" /></label>
            <label>Purchase cost (₹)<input name="cost" type="number" step="any" min="0" required value="${p.cost != null ? p.cost / 100 : ''}" /></label>
            <label>Stock quantity<input name="qty" type="number" step="any" min="0" required value="${p.qty ?? ''}" /></label>
            <label>Low-stock threshold<input name="minimum" type="number" step="any" min="0" value="${p.minimum ?? 5}" /></label>
            <label>Unit<select name="unit">${S.units.map(u => `<option ${p.unit === u ? 'selected' : ''}>${esc(u)}</option>`).join('')}</select></label>
            <label>GST %<input name="gst_rate" type="number" step="any" min="0" max="28" value="${p.gst_rate ?? S.shop.tax_rate ?? 0}" /></label>
            <label>Supplier Lead Time (days)<input name="lead_time_days" type="number" min="1" value="${p.lead_time_days ?? 3}" /></label>
            ${S.type === 'Electronics' || S.type === 'Hardware' || S.type === 'Electrical' ? `<label>Warranty (months)<input name="warranty_months" type="number" min="0" value="${p.warranty_months ?? 12}" /></label>` : ''}
            ${S.type === 'Hardware' || S.type === 'Stationery' ? `<label>Pack Size (pieces/pack)<input name="pack_size" type="number" min="1" value="${p.pack_size ?? 1}" /></label>` : ''}
            ${isLengthBiz ? `<label>Std. ${esc(S.shop.piece_label)} Length (m/ft)<input name="standard_length" type="number" step="any" min="0.5" value="${p.standard_length ?? 6}" /></label>` : ''}
            ${S.fields.map(k => `<label>${esc(k.replace(/_/g, ' '))}<input name="attr_${esc(k)}" type="${k === 'expiry' ? 'date' : 'text'}" value="${esc(a[k] || '')}" /></label>`).join('')}
          </div>
          ${S.type === 'Medical' ? `<label style="display:inline-flex;align-items:center;gap:8px;cursor:pointer"><input type="checkbox" name="prescription_req" value="1" style="width:auto" ${p.prescription_req ? 'checked' : ''} /> Prescription Required (Rx)</label><br/>` : ''}
          <button>Save Product</button>
        </form>
      </div>

      <div class="panel">
        <div class="panel-head">
          <h3>Product Catalog (${S.products.length})</h3>
          <input placeholder="Filter catalog..." style="max-width:260px" oninput="filterTable(this)" />
        </div>
        ${renderTable(
          ['SKU', 'Product', 'Category', 'Stock', 'Price', 'Cost', 'GST', 'Actions'],
          S.products.map(pr => [
            `<code>${esc(pr.sku)}</code>`,
            `<b>${esc(pr.name)}</b>${pr.prescription_req ? ' <span class="badge danger">Rx</span>' : ''}<br/><small class="muted">${esc(Object.entries(JSON.parse(pr.attrs || '{}')).map(([k, v]) => `${k}:${v}`).join(' · '))}</small>`,
            esc(pr.category || 'General'),
            `<span class="${pr.qty <= pr.minimum ? 'badge danger' : 'badge ok'}">${pr.qty} ${esc(pr.unit)}</span>`,
            rs(pr.price),
            rs(pr.cost),
            `${pr.gst_rate || 0}%`,
            `<div class="row" style="gap:6px">
              <button type="button" class="secondary sm" onclick="editProd=S.products.find(x=>x.id===${pr.id});views.Products()">Edit</button>
              ${isBatchBiz ? `<button type="button" class="sm" onclick="openAddBatchModal(${pr.id})">+Batch</button>` : ''}
              ${isLengthBiz && ['metre', 'foot'].includes(pr.unit) ? `<button type="button" class="sm" onclick="openAddPipeModal(${pr.id})">+${esc(S.shop.piece_label)}</button>` : ''}
              <button type="button" class="danger sm" onclick="archiveProduct(${pr.id})">Archive</button>
            </div>`
          ])
        )}
      </div>`;

    $('prod-form').onsubmit = async e => {
      e.preventDefault();
      const raw = formObj(e.target);
      const attrs = {};
      S.fields.forEach(k => { if (raw['attr_' + k]) attrs[k] = raw['attr_' + k]; delete raw['attr_' + k]; });
      raw.prescription_req = !!(e.target.prescription_req && e.target.prescription_req.checked);
      raw.attrs = attrs;
      if (editProd) raw.id = editProd.id;
      try { await api('product', raw); editProd = null; toast('Product saved!'); await refresh(); }
      catch (err) { toast(err.message, true); }
    };
  },

  Inventory() {
    const reorderMap = {};
    (S.insights.stock?.reorder || []).forEach(r => reorderMap[r.product_id] = r);
    $('view').innerHTML = `
      <div class="panel">
        <div class="panel-head">
          <h3>Live Stock &amp; Safety Levels</h3>
          <div class="row">
            <a href="/api/export?type=inventory" class="badge" style="text-decoration:none;padding:8px 12px">Export Inventory CSV</a>
            <a href="/api/export?type=audit" class="badge info" style="text-decoration:none;padding:8px 12px">Export Audit Trail CSV</a>
          </div>
        </div>
        ${renderTable(
          ['SKU', 'Product', 'Available', 'Min / Safety', 'Stockout Est.', 'Status'],
          S.products.map(p => {
            const rr = reorderMap[p.id];
            return [
              `<code>${esc(p.sku)}</code>`,
              esc(p.name),
              `<b>${p.qty} ${esc(p.unit)}</b>`,
              `${p.minimum} / ${rr ? rr.safety_stock : p.minimum}`,
              rr && rr.days_left !== null ? `${rr.days_left}d (${esc(rr.stockout_date || '')})` : 'Healthy / N/A',
              p.qty <= p.minimum ? `<span class="badge danger">Low Stock</span>` : (rr ? `<span class="badge warn">Reorder Soon</span>` : `<span class="badge ok">In Stock</span>`)
            ];
          })
        )}
      </div>

      ${S.batches.length ? `
      <div class="panel">
        <div class="panel-head"><h3>FEFO Batch Registry (Sorted Earliest Expiry First)</h3></div>
        ${renderTable(
          ['Batch #', 'Product', 'Expiry', 'Qty Remaining', 'Unit Cost'],
          S.batches.map(b => {
            const p = S.products.find(x => x.id === b.product) || { name: 'Item', unit: 'unit' };
            const expired = b.expiry && b.expiry < new Date().toISOString().slice(0, 10);
            return [`<code>${esc(b.batch_no)}</code>`, esc(p.name), `<span class="badge ${expired ? 'danger' : 'info'}">${esc(b.expiry || 'No Expiry')}</span>`, `${b.qty} ${esc(p.unit)}`, rs(b.cost)];
          })
        )}
      </div>` : ''}

      <div class="panel">
        <div class="panel-head"><h3>Expanded Audit Trail (User, Action, Previous -> Updated)</h3></div>
        ${renderTable(
          ['Product', 'Action', 'Prev -> New', 'Delta', 'Reason', 'User', 'Timestamp'],
          S.movements.slice(0, 50).map(m => [
            esc(m.name),
            `<span class="badge info">${esc(m.action || 'Stock')}</span>`,
            `${esc(m.prev_value || '-')} -> <b>${esc(m.new_value || '-')}</b>`,
            `<span class="badge ${m.delta >= 0 ? 'ok' : 'warn'}">${m.delta > 0 ? '+' : ''}${m.delta}</span>`,
            esc(m.reason),
            esc(m.user_email || ('User #' + m.user)),
            esc(m.created.replace('T', ' '))
          ])
        )}
      </div>`;
  },

  'Smart Stock'() {
    const exp = S.insights.expiry || { expired: [], critical: [], warning: [], total_exposure: 0 };
    const stk = S.insights.stock || { reorder: [], dead_stock: [], overstock: [], fast_movers: [], slow_movers: [], total_reorder_budget: 0, total_capital_blocked: 0 };

    $('view').innerHTML = `
      <div class="kpi-grid">
        <div class="kpi ${stk.reorder.length ? 'warn' : 'ok'}"><small>Smart Reorder Budget</small><strong>${rs(stk.total_reorder_budget)}</strong><small>${stk.reorder.length} SKU(s) to order</small></div>
        <div class="kpi ${exp.total_exposure ? 'danger' : 'ok'}"><small>Expiry Loss Exposure</small><strong>${rs(exp.total_exposure)}</strong><small>${exp.expired.length + exp.critical.length + exp.warning.length} batch(es)</small></div>
        <div class="kpi ${stk.total_capital_blocked ? 'warn' : 'ok'}"><small>Dead-Stock Capital Blocked</small><strong>${rs(stk.total_capital_blocked)}</strong><small>${stk.dead_stock.length} SKU(s)</small></div>
        <div class="kpi"><small>Overstocked SKUs</small><strong>${(stk.overstock || []).length}</strong><small>&gt;60 days supply</small></div>
      </div>

      <div class="panel">
        <div class="panel-head"><h3>Product ID-Based Stockout &amp; Reorder Forecast</h3></div>
        ${renderTable(
          ['Product', 'Available', 'Daily Demand', 'Safety Stock', 'Est. Stockout', 'Recommended Order', 'Est. Cost', 'Action'],
          stk.reorder.map(r => [
            `<b>${esc(r.name)}</b><br/><small class="muted">Lead: ${r.lead_time_days}d</small>`,
            `${r.current_qty} ${esc(r.unit)}`,
            `${r.avg_daily_sales}/day`,
            `${r.safety_stock} ${esc(r.unit)}`,
            r.days_left !== null ? `<span class="badge ${r.urgency === 'Critical' ? 'danger' : 'warn'}">${r.days_left}d (${esc(r.stockout_date)})</span>` : '<span class="badge warn">Below Min</span>',
            `<b>${r.recommended_qty} ${esc(r.unit)}</b>`,
            rs(r.estimated_cost),
            `<button type="button" class="sm" onclick="draftPurchaseOrder(${r.product_id}, ${r.recommended_qty})">Draft PO</button>`
          ]),
          'All inventory items have sufficient stock!'
        )}
      </div>

      <div class="grid-2">
        <div class="panel">
          <h3>Fast-Moving vs Slow-Moving Products</h3>
          ${renderTable(
            ['Classification', 'Product', 'Daily Demand', 'On Hand'],
            [
              ...(stk.fast_movers || []).map(f => [`<span class="badge ok">Fast Mover</span>`, esc(f.name), `${f.daily_demand}/day`, `${f.qty} ${esc(f.unit)}`]),
              ...(stk.slow_movers || []).map(s => [`<span class="badge warn">Slow Mover</span>`, esc(s.name), `${s.daily_demand}/day`, `${s.qty} ${esc(s.unit)}`])
            ],
            'Record more sales to classify velocity.'
          )}
        </div>
        <div class="panel">
          <h3>Dead-Stock &amp; Overstock Detection</h3>
          ${renderTable(
            ['Type', 'Product', 'Qty', 'Blocked / Excess', 'Advice'],
            [
              ...(stk.dead_stock || []).map(d => [`<span class="badge danger">Dead Stock</span>`, esc(d.name), `${d.qty} ${esc(d.unit)}`, rs(d.capital_blocked), esc(d.recommendation)]),
              ...(stk.overstock || []).map(o => [`<span class="badge info">Overstock</span>`, esc(o.name), `${o.qty} ${esc(o.unit)}`, `${o.days_left}d supply`, 'Pause reordering'])
            ],
            'No dead stock or overstock detected!'
          )}
        </div>
      </div>

      <div class="panel">
        <div class="panel-head"><h3>FEFO Expiry Loss Prevention</h3></div>
        ${renderTable(
          ['Severity', 'Product', 'Batch', 'Qty', 'Days Left', 'Loss at Risk', 'Action Plan'],
          [...exp.expired, ...exp.critical, ...exp.warning].map(x => [
            `<span class="badge ${x.severity === 'expired' ? 'danger' : 'warn'}">${esc(x.severity.toUpperCase())}</span>`,
            `<b>${esc(x.product_name)}</b>`, `<code>${esc(x.batch_no)}</code>`, `${x.qty} ${esc(x.unit)}`,
            x.days_left < 0 ? `${Math.abs(x.days_left)}d ago` : `${x.days_left}d`,
            `<b>${rs(x.loss_value)}</b>`, esc(x.recommendation)
          ]),
          'Zero expired or near-expiry batches!'
        )}
      </div>`;
  },

  'Wastage Intelligence'() {
    const w = S.insights.wastage || { reusable_remnants: [], scrap_pieces: [], recent_logs: [], scrap_threshold: 0.3, full_pieces_count: 0, reusable_value: 0, month_scrap_length: 0, month_scrap_value: 0, total_scrap_length: 0, total_scrap_value: 0 };
    const lenProds = S.products.filter(p => ['metre', 'foot'].includes(p.unit));
    const activeSegs = (S.pipe_segments || []).filter(sg => sg.status === 'available' || sg.status === 'remnant');

    $('view').innerHTML = `
      <div class="kpi-grid">
        <div class="kpi ok"><small>Reusable Leftovers</small><strong>${w.reusable_remnants.length}</strong><small>Worth ${rs(w.reusable_value)}</small></div>
        <div class="kpi"><small>Full Untouched ${esc(S.shop.piece_label)}s</small><strong>${w.full_pieces_count}</strong><small>Preserved by best-fit</small></div>
        <div class="kpi warn"><small>This Month Wastage</small><strong>${w.month_scrap_length}m</strong><small>Value ${rs(w.month_scrap_value)}</small></div>
        <div class="kpi"><small>Min Reusable Threshold</small><strong>${w.scrap_threshold}m</strong><small>Configurable in Settings</small></div>
      </div>

      <div class="panel">
        <div class="panel-head">
          <h3>Intelligent ${esc(S.shop.piece_label)} Cutting Simulator</h3>
          <span class="badge ok">Green: Sold · Yellow: Reusable Leftover · Red: Scrap</span>
        </div>
        ${lenProds.length ? `
        <div class="row">
          <select id="sim-pipe-prod" class="grow">${lenProds.map(p => `<option value="${p.id}">${esc(p.name)} (${p.qty} ${esc(p.unit)})</option>`).join('')}</select>
          <input id="sim-pipe-len" type="number" step="any" min="0.1" value="2" style="max-width:140px" placeholder="Length (m)" />
          <button type="button" onclick="runPipeSimulator()">Find Best-Fit ${esc(S.shop.piece_label)}</button>
        </div>
        <div id="sim-pipe-out" style="margin-top:14px"></div>` : '<p class="muted">Add a length-based product (metre/foot) in Products to simulate best-fit cuts.</p>'}
      </div>

      <div class="panel">
        <div class="panel-head"><h3>Individual ${esc(S.shop.piece_label)} Inventory (${activeSegs.length} active pieces)</h3></div>
        ${renderTable(
          ['Piece #', 'Product', 'Visual Length', 'Remaining / Orig', 'Status', 'Action'],
          activeSegs.map(sg => {
            const p = S.products.find(x => x.id === sg.product) || { name: 'Item', unit: 'm' };
            const pct = Math.min(100, Math.round((sg.remaining_length / sg.original_length) * 100));
            return [
              `#${sg.id}`, esc(p.name),
              `<div style="min-width:150px"><div class="pipe-bar"><div class="pipe-used" style="width:${100 - pct}%"></div><div class="pipe-rem" style="width:${pct}%"></div></div></div>`,
              `<b>${sg.remaining_length} / ${sg.original_length} ${esc(p.unit)}</b>`,
              `<span class="badge ${sg.status === 'remnant' ? 'warn' : 'ok'}">${sg.status === 'remnant' ? 'Reusable Leftover' : 'Full Piece'}</span>`,
              `<button type="button" class="danger sm" onclick="markSegmentScrap(${sg.id})">Mark Scrap</button>`
            ];
          }),
          'No active physical pieces.'
        )}
      </div>

      <div class="panel">
        <div class="panel-head"><h3>Cutting Wastage &amp; Scrap History (Total: ${w.total_scrap_length}m · ${rs(w.total_scrap_value)})</h3></div>
        ${renderTable(
          ['Product', 'Piece #', 'Cut Length', 'Wasted Scrap', 'Wastage Value', 'Reason', 'Time'],
          (w.recent_logs || []).map(l => [
            esc(l.product_name || ('Product #' + l.product_id)),
            l.piece_id ? `#${l.piece_id}` : '-',
            `${l.cut_length}m`,
            `<span class="badge danger">${l.wasted_length}m</span>`,
            `<b>${rs(l.cost_value)}</b>`,
            esc(l.reason),
            esc((l.created_at || '').replace('T', ' '))
          ]),
          'Zero material wastage recorded yet!'
        )}
      </div>`;
  },

  Suppliers() {
    const comps = S.insights.supplier_comparison || [];
    const pre = draftPoPrefill;
    draftPoPrefill = null;
    const preProd = pre ? S.products.find(p => p.id === pre.productId) : S.products[0];

    $('view').innerHTML = `
      <div class="grid-2">
        <div class="panel">
          <h3>Add Supplier</h3>
          <form id="sup-form">
            <div class="fields">
              <label>Supplier name<input name="name" required /></label>
              <label>Phone<input name="phone" type="tel" required /></label>
              <label>Lead Time (days)<input name="lead_time_days" type="number" min="1" value="3" /></label>
              <label>GSTIN (optional)<input name="gstin" /></label>
            </div>
            <button>Add Supplier</button>
          </form>
        </div>

        <div class="panel">
          <h3>Record Supplier Quote (Price Comparison)</h3>
          <form id="quote-form">
            <div class="fields">
              <label>Product<select name="product_id">${S.products.map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join('')}</select></label>
              <label>Supplier<select name="supplier_id">${S.suppliers.map(s => `<option value="${s.id}">${esc(s.name)}</option>`).join('')}</select></label>
              <label>Unit Cost (₹)<input name="unit_price" type="number" step="any" min="0.01" required /></label>
              <label>Lead Time (days)<input name="lead_time_days" type="number" min="1" value="3" /></label>
            </div>
            <button>Save Supplier Quote</button>
          </form>
        </div>
      </div>

      <div class="panel">
        <div class="panel-head"><h3>Create Purchase Order / Receive Stock</h3>${pre ? '<span class="badge ok">Pre-filled from Smart Stock Alert</span>' : ''}</div>
        <form id="po-form">
          <div class="fields">
            <label>Supplier<select name="supplier_id"><option value="">Direct / Walk-in Purchase</option>${S.suppliers.map(s => `<option value="${s.id}">${esc(s.name)} (${s.lead_time_days || 3}d lead)</option>`).join('')}</select></label>
            <label>Product<select name="product_id" id="po-prod">${S.products.map(p => `<option value="${p.id}" ${pre && p.id === pre.productId ? 'selected' : ''}>${esc(p.name)} (Cur: ${p.qty} ${esc(p.unit)})</option>`).join('')}</select></label>
            <label>Order Quantity<input name="qty" type="number" step="any" min="0.1" required value="${pre ? pre.recQty : 10}" /></label>
            <label>Unit Cost (₹)<input name="unit_cost" type="number" step="any" min="0.01" required value="${preProd ? (preProd.cost / 100) : ''}" /></label>
            <label>PO Status<select name="status"><option value="Received">Receive Stock Immediately</option><option value="Pending">Pending Delivery (Order Placed)</option></select></label>
            ${['Medical', 'Grocery', 'Cosmetics'].includes(S.type) ? `<label>Batch #<input name="batch_no" placeholder="B-NEW" /></label><label>Expiry Date<input name="expiry" type="date" /></label>` : ''}
          </div>
          <button>Submit Purchase Order</button>
        </form>
      </div>

      <div class="panel">
        <div class="panel-head"><h3>Supplier Price Comparison &amp; Savings</h3></div>
        ${renderTable(
          ['Product', 'Best Supplier', 'Best Unit Price', 'Savings / 100 Units', 'All Recorded Quotes'],
          comps.map(c => [
            `<b>${esc(c.product_name)}</b>`,
            `<span class="badge ok">${esc(c.best_supplier)}</span>`,
            `<b>${rs(c.best_unit_price)}</b> / ${esc(c.unit)}`,
            c.savings_100_units > 0 ? `<span class="badge ok">Save ${rs(c.savings_100_units)}</span>` : '<span class="muted">Single quote</span>',
            c.quotes.map(q => `${esc(q.supplier_name)}: ${rs(q.unit_price)} (${q.lead_time_days}d)`).join(' · ')
          ]),
          'Add quotes above to compare supplier prices.'
        )}
      </div>

      <div class="panel">
        <div class="panel-head"><h3>Purchase Orders &amp; Pending Deliveries</h3></div>
        ${renderTable(
          ['PO #', 'Supplier', 'Items', 'Total Cost', 'Status', 'Date', 'Action'],
          S.purchases.map(po => [
            `#${po.id}`, esc(po.supplier_name || 'Direct'),
            JSON.parse(po.items || '[]').map(i => `${esc(i.name)} × ${i.qty}`).join(', '),
            `<b>${rs(po.total)}</b>`,
            `<span class="badge ${po.status === 'Received' ? 'ok' : 'warn'}">${esc(po.status)}</span>`,
            esc(po.created_at.replace('T', ' ')),
            po.status !== 'Received' ? `<button type="button" class="sm" onclick="receivePO(${po.id})">Mark Received</button>` : '<span class="muted">Stocked</span>'
          ])
        )}
      </div>`;

    $('sup-form').onsubmit = async e => {
      e.preventDefault();
      try { await api('supplier', formObj(e.target)); toast('Supplier added'); await refresh(); }
      catch (err) { toast(err.message, true); }
    };
    $('quote-form').onsubmit = async e => {
      e.preventDefault();
      try { await api('supplier-quote', formObj(e.target)); toast('Quote saved'); await refresh(); }
      catch (err) { toast(err.message, true); }
    };
    $('po-form').onsubmit = async e => {
      e.preventDefault();
      const d = formObj(e.target);
      try {
        await api('purchase', { supplier_id: d.supplier_id || null, status: d.status, items: [{ product_id: d.product_id, qty: d.qty, unit_cost: d.unit_cost, batch_no: d.batch_no || '', expiry: d.expiry || '' }] });
        toast(d.status === 'Received' ? 'Stock received & PO saved!' : 'Pending PO recorded!');
        await refresh();
      } catch (err) { toast(err.message, true); }
    };
  },

  'Returns & Warranty'() {
    $('view').innerHTML = `
      <div class="grid-2">
        <div class="panel">
          <h3>Warranty &amp; Serial Lookup Assistant</h3>
          <p class="muted">Search by Customer Phone, Serial Number, or Product even if the bill is lost.</p>
          <input id="war-search" placeholder="Enter phone, serial number, or product..." oninput="filterWarrantyList()" />
          <div id="war-table" style="margin-top:12px"></div>
        </div>

        ${S.role === 'Admin' ? `
        <div class="panel">
          <h3>Process Return, Refund &amp; Restocking</h3>
          <form id="ret-form">
            <label>Select Invoice
              <select name="sale_id" id="ret-sale" onchange="renderReturnItems()">
                ${S.sales.filter(s => s.status !== 'Returned').map(s => `<option value="${s.id}">Invoice #${s.id} · ${rs(s.total)} · ${esc(s.created.slice(0, 10))}</option>`).join('')}
              </select>
            </label>
            <div id="ret-items-box" style="margin:10px 0"></div>
            <div class="fields">
              <label>Item Condition
                <select name="condition">
                  <option value="Resellable">Resellable (Restock to Inventory)</option>
                  <option value="Damaged">Damaged (Log Wastage, Do Not Restock)</option>
                </select>
              </label>
              <label>Refund Method
                <select name="refund_method">
                  <option value="Cash">Cash</option>
                  <option value="UPI">UPI</option>
                  <option value="Credit Adjustment">Credit Adjustment (Khata)</option>
                </select>
              </label>
              <label>Reason<input name="reason" placeholder="Defective / Exchange" /></label>
            </div>
            <button>Process Return &amp; Refund</button>
          </form>
        </div>` : `<div class="panel"><h3>Returns</h3><p class="muted">Please ask a Shop Admin to process returns &amp; refunds.</p></div>`}
      </div>

      <div class="panel">
        <h3>Return &amp; Refund History</h3>
        ${renderTable(
          ['Return #', 'Invoice #', 'Items', 'Condition', 'Refund', 'Method', 'Date'],
          S.returns.map(r => [
            `#${r.id}`, `#${r.sale_id}`,
            JSON.parse(r.items || '[]').map(i => `${esc(i.name)} × ${i.qty}`).join(', '),
            `<span class="badge ${r.restocked ? 'ok' : 'danger'}">${esc(r.condition || (r.restocked ? 'Resellable' : 'Damaged'))}</span>`,
            `<b>${rs(r.total_refund)}</b>`, esc(r.refund_method), esc(r.created_at.replace('T', ' '))
          ])
        )}
      </div>`;

    filterWarrantyList();
    if ($('ret-form')) {
      renderReturnItems();
      $('ret-form').onsubmit = async e => {
        e.preventDefault();
        const saleId = $('ret-sale').value;
        if (!saleId) return;
        const items = Array.from(document.querySelectorAll('.ret-qty-input')).map(inp => ({ id: Number(inp.dataset.pid), qty: Number(inp.value || 0) })).filter(x => x.qty > 0);
        const d = formObj(e.target);
        try {
          await api('return', { sale_id: Number(saleId), items, condition: d.condition, refund_method: d.refund_method, reason: d.reason, restock: d.condition === 'Resellable' });
          toast('Return processed!');
          await refresh();
        } catch (err) { toast(err.message, true); }
      };
    }
  },

  'Digital Khata'() {
    const today = new Date().toISOString().slice(0, 10);
    const totalPending = sum(S.customers, 'balance');
    const overdueCount = S.customers.filter(c => c.balance > 0 && c.due_date && c.due_date < today).length;

    $('view').innerHTML = `
      <div class="kpi-grid">
        <div class="kpi warn"><small>Total Pending Khata</small><strong>${rs(totalPending)}</strong><small>${S.customers.filter(c => c.balance > 0).length} active accounts</small></div>
        <div class="kpi ${overdueCount ? 'danger' : 'ok'}"><small>Overdue Accounts</small><strong>${overdueCount}</strong><small>Past payment due date</small></div>
        <div class="kpi"><small>Registered Customers</small><strong>${S.customers.length}</strong><small>Credit limit enabled</small></div>
      </div>

      <div class="grid-2">
        <div class="panel">
          <h3>Add Customer</h3>
          <form id="cust-form">
            <div class="fields">
              <label>Customer Name<input name="name" required /></label>
              <label>Phone<input name="phone" type="tel" required /></label>
              <label>Credit Limit (₹)<input name="credit_limit" type="number" min="0" value="50000" /></label>
              <label>Default Due Date<input name="due_date" type="date" /></label>
            </div>
            <button>Save Customer</button>
          </form>
        </div>

        <div class="panel">
          <h3>Customer Credit Ledger &amp; Statements</h3>
          ${renderTable(
            ['Customer', 'Pending / Limit', 'Due Date', 'Actions'],
            S.customers.map(c => {
              const overdue = c.balance > 0 && c.due_date && c.due_date < today;
              const waPhone = (c.phone || '').replace(/\D/g, '');
              const waMsg = encodeURIComponent(`Namaste ${c.name}, reminder from ${S.shop.name}: pending Khata balance ${rs(c.balance)}. Please pay via UPI (${S.shop.upi_id || 'at store'}).`);
              return [
                `<b>${esc(c.name)}</b><br/><small class="muted">${esc(c.phone)}</small>`,
                `<span class="badge ${c.balance > 0 ? (overdue ? 'danger' : 'warn') : 'ok'}">${rs(c.balance)}</span><br/><small class="muted">Limit ${rs(c.credit_limit || 5000000)}</small>`,
                c.due_date ? `<span class="badge ${overdue ? 'danger' : 'info'}">${esc(c.due_date)}${overdue ? ' OVERDUE' : ''}</span>` : '<span class="muted">-</span>',
                `<div class="row" style="gap:5px">
                  ${c.balance > 0 ? `<button type="button" class="sm" onclick="openRepayModal(${c.id})">Receive</button>` : ''}
                  ${c.balance > 0 && waPhone ? `<a href="https://wa.me/91${esc(waPhone)}?text=${waMsg}" target="_blank" rel="noopener" class="badge ok" style="text-decoration:none;padding:5px 9px">WhatsApp</a>` : ''}
                  <a href="/api/export?type=customer&id=${c.id}" class="badge info" style="text-decoration:none;padding:5px 9px">Statement</a>
                </div>`
              ];
            })
          )}
        </div>
      </div>

      <div class="panel">
        <h3>Khata Transaction History</h3>
        ${renderTable(
          ['Customer', 'Amount', 'Due Date', 'Note', 'Date'],
          S.credits.map(cr => [
            esc(cr.customer_name || ('Customer #' + cr.customer)),
            `<span class="badge ${cr.amount > 0 ? 'warn' : 'ok'}">${cr.amount > 0 ? '+' : ''}${rs(cr.amount)}</span>`,
            esc(cr.due_date || '-'),
            esc(cr.note || (cr.amount > 0 ? 'Credit Sale' : 'Repayment')),
            esc(cr.created.replace('T', ' '))
          ])
        )}
      </div>`;

    $('cust-form').onsubmit = async e => {
      e.preventDefault();
      try { await api('customer', formObj(e.target)); toast('Customer added'); await refresh(); }
      catch (err) { toast(err.message, true); }
    };
  },

  Reports() {
    const validSales = S.sales.filter(s => s.status !== 'Cancelled');
    const rev = sum(validSales, 'total');
    const cost = sum(validSales, 'cost');
    const tax = sum(validSales, 'tax_total');
    const exp = sum(S.expenses, 'amount');
    const net = rev - cost - exp;
    const pay = S.insights.analytics?.payment_split || {};
    const tops = S.insights.analytics?.top_products || [];

    $('view').innerHTML = `
      <div class="kpi-grid">
        <div class="kpi ok"><small>Total Revenue</small><strong>${rs(rev)}</strong><small>Includes GST ${rs(tax)}</small></div>
        <div class="kpi"><small>Cost of Goods (COGS)</small><strong>${rs(cost)}</strong><small>Gross margin ${rev ? (((rev - cost) / rev) * 100).toFixed(1) : 0}%</small></div>
        <div class="kpi warn"><small>Shop Expenses</small><strong>${rs(exp)}</strong><small>${S.expenses.length} entry(s)</small></div>
        <div class="kpi ${net >= 0 ? 'ok' : 'danger'}"><small>Estimated Net Profit</small><strong>${rs(net)}</strong><small>Cash ${rs(pay.Cash)} · UPI ${rs(pay.UPI)} · Split ${rs(pay.Split)}</small></div>
      </div>

      <div class="panel">
        <div class="panel-head">
          <h3>30-Day Revenue Trend &amp; Exports</h3>
          <div class="row">
            <a href="/api/export?type=sales" class="badge" style="text-decoration:none;padding:8px 12px">Export Sales CSV</a>
            <a href="/api/export?type=inventory" class="badge info" style="text-decoration:none;padding:8px 12px">Export Stock CSV</a>
          </div>
        </div>
        ${renderBarChart(S.insights.analytics?.monthly_series || [])}
      </div>

      <div class="grid-2">
        <div class="panel">
          <h3>Top Selling Products</h3>
          ${renderTable(['Product', 'Units Sold', 'Revenue'], tops.map(t => [esc(t.name), t.qty, `<b>${rs(t.revenue)}</b>`]))}
        </div>
        <div class="panel">
          <h3>Record Shop Expense</h3>
          <form id="exp-form">
            <div class="fields">
              <label>Expense Name<input name="name" required placeholder="Shop rent / Electricity" /></label>
              <label>Category<select name="category"><option>Rent</option><option>Utilities</option><option>Salaries</option><option>Transport</option><option>Operations</option></select></label>
              <label>Amount (₹)<input name="amount" type="number" step="any" min="0.01" required /></label>
            </div>
            <button>Save Expense</button>
          </form>
          <div style="margin-top:12px">${renderTable(['Expense', 'Category', 'Amount', 'Date'], S.expenses.slice(0, 6).map(e => [esc(e.name), esc(e.category), rs(e.amount), esc(e.created.slice(0, 10))]))}</div>
        </div>
      </div>`;

    $('exp-form').onsubmit = async e => {
      e.preventDefault();
      try { await api('expense', formObj(e.target)); toast('Expense recorded'); await refresh(); }
      catch (err) { toast(err.message, true); }
    };
  },

  Settings() {
    $('view').innerHTML = `
      <div class="grid-2">
        <div class="panel">
          <h3>Shop Profile, GST &amp; Wastage Settings</h3>
          <form id="shop-settings-form">
            <div class="fields">
              <label>Shop Name<input name="name" value="${esc(S.shop.name)}" required /></label>
              <label>Owner Name<input name="owner_name" value="${esc(S.shop.owner_name || '')}" /></label>
              <label>Phone<input name="phone" value="${esc(S.shop.phone || '')}" /></label>
              <label>GSTIN<input name="gstin" value="${esc(S.shop.gstin || '')}" /></label>
              <label>UPI ID (for POS QR)<input name="upi_id" value="${esc(S.shop.upi_id || '')}" placeholder="myshop@upi" /></label>
              <label>Default GST %<input name="tax_rate" type="number" step="any" min="0" max="28" value="${S.shop.tax_rate || 0}" /></label>
              <label>Min Reusable Length (m)<input name="scrap_threshold" type="number" step="any" min="0.05" value="${S.shop.scrap_threshold || 0.3}" /></label>
            </div>
            <label>Shop Address (for receipts)<input name="address" value="${esc(S.shop.address || '')}" /></label>
            <label>Custom Product Fields (comma-separated)<input name="custom_fields" value="${esc((S.shop.custom_fields || []).join(', '))}" placeholder="e.g. shelf_no, color" /></label>
            <button>Save Shop Settings</button>
          </form>
          <hr style="border:0;border-top:1px solid var(--line);margin:18px 0" />
          <button type="button" class="secondary" onclick="loadDemoData()">Load Sample Industry Demo Data</button>
        </div>

        <div class="panel">
          <h3>Employee &amp; Cashier Access</h3>
          <form id="cashier-form">
            <div class="fields">
              <label>Staff Name<input name="name" placeholder="Cashier name" /></label>
              <label>Cashier Email<input name="email" type="email" required /></label>
              <label>Password (8+ chars)<input name="password" type="password" minlength="8" required /></label>
            </div>
            <button>Create Cashier Account</button>
          </form>
          <div style="margin-top:14px">
            ${renderTable(
              ['Name', 'Email', 'Role', 'Status', 'Actions'],
              (S.employees || []).map(emp => [
                esc(emp.name || 'Staff'), esc(emp.email), `<span class="badge">${esc(emp.role)}</span>`,
                emp.active ? '<span class="badge ok">Active</span>' : '<span class="badge danger">Disabled</span>',
                emp.id !== S.user.id ? `<div class="row" style="gap:6px"><button type="button" class="secondary sm" onclick="toggleEmployee(${emp.id})">${emp.active ? 'Disable' : 'Enable'}</button><button type="button" class="sm" onclick="resetEmployeePw(${emp.id})">Reset PW</button></div>` : '<span class="muted">You</span>'
              ])
            )}
          </div>
        </div>
      </div>`;

    $('shop-settings-form').onsubmit = async e => {
      e.preventDefault();
      try { await api('settings/shop', formObj(e.target)); toast('Shop settings updated!'); await refresh(); }
      catch (err) { toast(err.message, true); }
    };
    $('cashier-form').onsubmit = async e => {
      e.preventDefault();
      try { await api('cashier', formObj(e.target)); toast('Cashier account created!'); await refresh(); }
      catch (err) { toast(err.message, true); }
    };
  },

  Transactions() {
    $('view').innerHTML = `<div class="panel"><h3>My Completed Bills</h3>${renderTable(
      ['Invoice', 'Date', 'Payment', 'Status', 'Total', 'Receipt'],
      S.sales.map(s => [`#${s.id}`, esc(s.created.replace('T', ' ')), esc(s.payment), esc(s.status), `<b>${rs(s.total)}</b>`, `<button type="button" class="secondary sm" onclick="viewReceipt(${s.id})">View</button>`])
    )}</div>`;
  }
};

/* ---------------- POS Helpers ---------------- */
function renderPosGrid() {
  const q = ($('pos-search')?.value || '').toLowerCase();
  const today = new Date().toISOString().slice(0, 10);
  const items = S.products.filter(p =>
    p.qty > 0 &&
    (posCategory === 'All' || (p.category || 'General') === posCategory) &&
    (p.name + ' ' + p.sku + ' ' + (p.category || '')).toLowerCase().includes(q)
  ).slice(0, 40);

  $('pos-grid').innerHTML = items.map(p => {
    const attrs = JSON.parse(p.attrs || '{}');
    const isExpired = attrs.expiry && attrs.expiry < today && !(S.batches || []).some(b => b.product === p.id && b.qty > 0 && (!b.expiry || b.expiry >= today));
    const quickBtns = S.type === 'Grocery' && p.unit === 'kg'
      ? `<div class="row" style="gap:4px">${[0.25, 0.5, 1, 2].map(v => `<button type="button" class="secondary sm" onclick="addCart(${p.id},${v})">${v < 1 ? (v * 1000) + 'g' : v + 'kg'}</button>`).join('')}</div>`
      : (['Plumbing', 'Hardware', 'Electrical', 'Fabric'].includes(S.type) && ['metre', 'foot'].includes(p.unit))
        ? `<div class="row" style="gap:4px">${[1, 2, 3].map(v => `<button type="button" class="secondary sm" onclick="addCart(${p.id},${v})">${v}${esc(p.unit[0])}</button>`).join('')}</div>`
        : (['Hardware', 'Stationery'].includes(S.type) && (p.pack_size || 1) > 1)
          ? `<div class="row" style="gap:4px"><button type="button" class="secondary sm" onclick="addCart(${p.id},${p.pack_size})">+1 Pack (${p.pack_size} ${esc(p.unit)})</button></div>`
          : '';

    return `<div class="pos-item ${isExpired ? 'expired' : ''}">
      <div>
        <div style="display:flex;justify-content:space-between;gap:6px">
          <b style="font-size:13px">${esc(p.name)}</b>
          ${p.prescription_req ? '<span class="badge danger">Rx</span>' : ''}
        </div>
        <small class="muted">${esc(p.sku)} · ${p.qty} ${esc(p.unit)}</small>
      </div>
      <div>
        <b style="font-size:15px;color:var(--brand-dark)">${rs(p.price)}</b> <small class="muted">/ ${esc(p.unit)}</small>
        ${p.qty <= p.minimum ? '<div><span class="badge warn">Low Stock</span></div>' : ''}
        ${isExpired ? '<div><span class="badge danger">EXPIRED</span></div>' : ''}
      </div>
      ${quickBtns}
      <button type="button" class="sm" ${isExpired ? 'disabled' : ''} onclick="addCart(${p.id},1)">+ Add to Bill</button>
    </div>`;
  }).join('') || '<p class="muted">No matching products in stock.</p>';
}

function quickBarcodeAdd() {
  const q = ($('pos-search')?.value || '').trim().toLowerCase();
  if (!q) return;
  const exact = S.products.find(p => p.sku.toLowerCase() === q) || S.products.find(p => p.name.toLowerCase().includes(q));
  if (exact && exact.qty > 0) {
    addCart(exact.id, 1);
    $('pos-search').value = '';
    renderPosGrid();
    toast(`Scanned & added ${exact.name}`);
  } else {
    toast('No in-stock SKU matched "' + q + '"', true);
  }
}

function addCart(pid, delta) {
  const p = S.products.find(x => x.id === pid);
  if (!p) return;
  const cur = cart[pid] ? Number(cart[pid].qty) : 0;
  const next = Math.round((cur + delta) * 1000) / 1000;
  if (next > p.qty) return toast(`Only ${p.qty} ${p.unit} available`, true);
  cart[pid] = { qty: next, serial_no: cart[pid]?.serial_no || '', discount: cart[pid]?.discount || 0 };
  renderPosCart();
  checkPipePreview(pid, next);
}

function setCartQty(pid, val) {
  const n = Number(val);
  if (!n || n <= 0) { delete cart[pid]; delete pipePreviews[pid]; }
  else {
    cart[pid] = { qty: n, serial_no: cart[pid]?.serial_no || '', discount: cart[pid]?.discount || 0 };
    checkPipePreview(pid, n);
  }
  renderPosCart();
}

function setCartItemDisc(pid, val) {
  if (!cart[pid]) return;
  cart[pid].discount = Math.max(0, Number(val || 0));
  renderPosCart();
}

async function checkPipePreview(pid, qty) {
  const p = S.products.find(x => x.id === pid);
  if (!p || !['metre', 'foot'].includes(p.unit) || !S.innovations.includes('pipe_cut')) return;
  try {
    const res = await api('pipe-cut-preview', { product_id: pid, length: qty });
    pipePreviews[pid] = res;
    renderPosCart();
  } catch {}
}

function renderPosCart() {
  if (!$('pos-cart')) return;
  const isElec = S.type === 'Electronics' || S.type === 'Hardware' || S.type === 'Electrical';
  let sub = 0, itemDiscSum = 0, tax = 0;
  const rows = Object.entries(cart).map(([id, item]) => {
    const p = S.products.find(x => x.id === Number(id));
    if (!p) return null;
    const lineSub = Math.round(p.price * item.qty);
    const iDisc = Math.min(lineSub, Math.round((item.discount || 0) * 100));
    const netSub = lineSub - iDisc;
    const gstRate = Number(p.gst_rate ?? S.shop.tax_rate ?? 0);
    const lineTax = Math.round(netSub * gstRate / 100);
    sub += lineSub;
    itemDiscSum += iDisc;
    tax += lineTax;
    const pp = pipePreviews[p.id];
    const pipeHint = pp && pp.ok ? `<div style="margin-top:4px"><span class="badge ok">${esc(pp.recommendation)}</span></div>` : '';
    const serInput = isElec ? `<input placeholder="Serial #" value="${esc(item.serial_no || '')}" oninput="cart[${p.id}].serial_no=this.value" style="margin-top:4px;padding:4px 8px;font-size:12px" />` : '';
    return [
      `<b>${esc(p.name)}</b><br/><small class="muted">${rs(p.price)} × ${item.qty} ${esc(p.unit)} (GST ${gstRate}%)</small>${pipeHint}${serInput}`,
      `<input type="number" step="any" min="0" value="${item.qty}" onchange="setCartQty(${p.id}, this.value)" style="width:72px;padding:5px" />`,
      `<input type="number" step="any" min="0" value="${item.discount || 0}" onchange="setCartItemDisc(${p.id}, this.value)" title="Item discount (₹)" style="width:66px;padding:5px" />`,
      `<b>${rs(netSub + lineTax)}</b>`,
      `<button type="button" class="ghost sm" onclick="setCartQty(${p.id}, 0)">✕</button>`
    ];
  }).filter(Boolean);

  const grossAfterItem = (sub - itemDiscSum) + tax;
  $('pos-cart').innerHTML = renderTable(['Item', 'Qty', 'Disc ₹', 'Total', ''], rows, 'Cart is empty — select or scan products.') +
    `<div style="margin-top:12px;padding:12px;background:var(--surface-alt);border-radius:10px;border:1px solid var(--line)">
      <div style="display:flex;justify-content:space-between"><span>Subtotal</span><b>${rs(sub)}</b></div>
      <div style="display:flex;justify-content:space-between"><span>Item Discounts</span><span>-${rs(itemDiscSum)}</span></div>
      <div style="display:flex;justify-content:space-between"><span>GST / Tax</span><b>${rs(tax)}</b></div>
      <div style="display:flex;justify-content:space-between;font-size:18px;margin-top:6px;padding-top:6px;border-top:1px solid var(--line)"><span>Payable</span><strong id="pos-payable" data-gross="${grossAfterItem}">${rs(grossAfterItem)}</strong></div>
    </div>`;
  updatePayPanel();
}

function updatePayPanel() {
  const el = $('pay-extra');
  const payEl = $('pos-payable');
  if (!el || !payEl) return;
  const gross = Number(payEl.dataset.gross || 0);
  const disc = Math.round(Number($('pos-discount')?.value || 0) * 100);
  const net = Math.max(0, gross - disc);
  payEl.textContent = rs(net);

  const mode = $('pos-payment')?.value;
  const defDue = new Date(Date.now() + 15 * 86400000).toISOString().slice(0, 10);
  if (mode === 'UPI') {
    const upiUri = `upi://pay?pa=${encodeURIComponent(S.shop.upi_id || 'easyretail@upi')}&pn=${encodeURIComponent(S.shop.name)}&am=${(net / 100).toFixed(2)}&cu=INR`;
    el.innerHTML = `<div style="display:flex;gap:14px;align-items:center;background:var(--surface-alt);padding:12px;border-radius:12px;border:1px solid var(--line)">
      ${generateQRMatrixSvg(upiUri)}
      <div style="flex:1">
        <b>Scan UPI QR · ${rs(net)}</b><br/>
        <small class="muted">UPI ID: ${esc(S.shop.upi_id || 'Configure in Settings')}</small>
        <label style="margin-top:6px">UPI Ref / UTR #<input name="upi_ref" placeholder="Optional UTR number" /></label>
      </div>
    </div>`;
  } else if (mode === 'Cash') {
    el.innerHTML = `<div class="fields">
      <label>Cash Received (₹)<input name="cash_received" type="number" step="any" min="0" value="${(net / 100).toFixed(2)}" oninput="$('cash-change').textContent=rs(Math.max(0, Math.round(this.value*100)-${net}))" /></label>
      <div style="padding-top:22px">Change to Return: <b id="cash-change">${rs(0)}</b></div>
    </div>`;
  } else if (mode === 'Split') {
    const half = (net / 200).toFixed(2);
    el.innerHTML = `<div class="fields" style="background:var(--surface-alt);padding:10px;border-radius:10px;border:1px solid var(--line)">
      <label>Upfront Paid (₹)<input name="split_paid_amount" type="number" step="any" min="0" max="${(net / 100).toFixed(2)}" value="${half}" oninput="$('split-khata-rem').textContent=rs(Math.max(0, ${net}-Math.round(this.value*100)))" /></label>
      <label>Upfront Method<select name="split_paid_method"><option value="UPI">UPI</option><option value="Cash">Cash</option><option value="Card">Card</option></select></label>
      <label>Khata Due Date<input name="due_date" type="date" value="${defDue}" /></label>
      <div style="padding-top:18px">Remaining to Digital Khata: <b id="split-khata-rem">${rs(net - Math.round(Number(half) * 100))}</b></div>
    </div>`;
  } else if (mode === 'Credit') {
    el.innerHTML = `<label>Khata Payment Due Date<input name="due_date" type="date" value="${defDue}" /></label>`;
  } else {
    el.innerHTML = '';
  }
}

function viewReceipt(saleId, pipeNotes = []) {
  const s = S.sales.find(x => x.id === saleId);
  if (!s) return;
  const items = JSON.parse(s.items || '[]');
  const cust = S.customers.find(c => c.id === s.customer);
  const payList = (S.payments || []).filter(pm => pm.sale_id === saleId);
  $('view').innerHTML = `
    <div id="printable-receipt" class="receipt-box">
      <div style="text-align:center;margin-bottom:14px">
        <h2 style="margin-bottom:4px">${esc(S.shop.name)}</h2>
        <small class="muted">${esc(S.shop.address || 'EasyRetail POS')} ${S.shop.phone ? '· ' + esc(S.shop.phone) : ''}</small><br/>
        ${S.shop.gstin ? `<small><b>GSTIN:</b> ${esc(S.shop.gstin)}</small><br/>` : ''}
        <span class="badge" style="margin-top:6px">Tax Invoice #${s.id}</span>
      </div>
      <p style="font-size:12px"><b>Date:</b> ${esc(s.created.replace('T', ' '))}<br/><b>Customer:</b> ${esc(cust ? cust.name + ' (' + cust.phone + ')' : 'Walk-in')}<br/><b>Payment:</b> ${esc(s.payment)} ${payList.length > 1 ? '(' + payList.map(p => p.method + ': ' + rs(p.amount)).join(', ') + ')' : ''}</p>
      ${renderTable(
        ['Item', 'Qty', 'Price', 'Tax', 'Total'],
        items.map(i => [
          `${esc(i.name)}${i.serial_no ? `<br/><small class="muted">SN: ${esc(i.serial_no)}</small>` : ''}${i.batches && i.batches.length ? `<br/><small class="muted">Batch: ${i.batches.map(b => esc(b.batch_no)).join(', ')}</small>` : ''}`,
          `${i.qty} ${esc(i.unit)}`, rs(i.price), rs(i.tax || 0), `<b>${rs(i.total)}</b>`
        ])
      )}
      <div style="margin-top:12px;font-size:13px">
        <div style="display:flex;justify-content:space-between"><span>Subtotal</span><span>${rs(s.subtotal || s.total)}</span></div>
        <div style="display:flex;justify-content:space-between"><span>GST / Tax</span><span>${rs(s.tax_total || 0)}</span></div>
        <div style="display:flex;justify-content:space-between"><span>Total Discount</span><span>-${rs(s.discount || 0)}</span></div>
        <div style="display:flex;justify-content:space-between;font-size:19px;font-weight:800;margin-top:6px;padding-top:6px;border-top:1px solid var(--line)"><span>Grand Total</span><span>${rs(s.total)}</span></div>
      </div>
      ${pipeNotes && pipeNotes.length ? `<div style="margin-top:10px;padding:8px;background:var(--brand-soft);border-radius:8px;font-size:12px"><b>Cut Plan:</b><br/>${pipeNotes.map(n => esc(n)).join('<br/>')}</div>` : ''}
      <p style="text-align:center;margin-top:16px;font-size:12px" class="muted">Thank you for shopping with ${esc(S.shop.name)}! · Powered by EasyRetail</p>
      <div class="row no-print" style="justify-content:center;margin-top:14px">
        <button type="button" onclick="window.print()">Print / Save PDF</button>
        <button type="button" class="secondary" onclick="downloadReceiptHtml(${s.id})">Download Receipt</button>
        <button type="button" class="secondary" onclick="go('Billing')">New Bill</button>
      </div>
    </div>`;
}

function downloadReceiptHtml(saleId) {
  const html = '<!doctype html><html><head><meta charset="utf-8"><title>Receipt #' + saleId + '</title></head><body style="font-family:system-ui;padding:24px">' + $('printable-receipt').innerHTML + '</body></html>';
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([html], { type: 'text/html' }));
  a.download = `EasyRetail_Invoice_${saleId}.html`;
  a.click();
}

/* ---------------- Modals & Actions ---------------- */
function openBarcodeScanner() {
  showModal(`
    <h3>Simulated Barcode / SKU Scanner</h3>
    <p class="muted">Click any SKU below to simulate scanning its barcode into the POS cart.</p>
    <div style="display:grid;gap:8px;max-height:360px;overflow-y:auto">
      ${S.products.filter(p => p.qty > 0).map(p => `
        <button type="button" class="secondary" style="justify-content:space-between" onclick="addCart(${p.id},1);closeModal();toast('Scanned ${esc(p.sku)}')">
          <span><b>${esc(p.sku)}</b> — ${esc(p.name)}</span>
          <span>${rs(p.price)}</span>
        </button>
      `).join('') || '<p class="muted">No products in stock.</p>'}
    </div>
    <div style="margin-top:14px;text-align:right"><button type="button" class="secondary" onclick="closeModal()">Close</button></div>
  `);
}

function openAddBatchModal(pid) {
  const p = S.products.find(x => x.id === pid);
  showModal(`
    <h3>Add New Batch · ${esc(p.name)}</h3>
    <form id="batch-modal-form">
      <label>Batch Number<input name="batch_no" required placeholder="B-2026" /></label>
      <label>Expiry Date<input name="expiry" type="date" required /></label>
      <label>Quantity (${esc(p.unit)})<input name="qty" type="number" step="any" min="0.1" required /></label>
      <label>Purchase Cost / unit (₹)<input name="cost" type="number" step="any" min="0" value="${p.cost / 100}" /></label>
      <div class="row" style="justify-content:flex-end;margin-top:12px">
        <button type="button" class="secondary" onclick="closeModal()">Cancel</button>
        <button>Add Batch</button>
      </div>
    </form>`);
  $('batch-modal-form').onsubmit = async e => {
    e.preventDefault();
    try { await api('batch', { ...formObj(e.target), product_id: pid }); closeModal(); toast('Batch added!'); await refresh(); }
    catch (err) { toast(err.message, true); }
  };
}

function openAddPipeModal(pid) {
  const p = S.products.find(x => x.id === pid);
  showModal(`
    <h3>Add ${esc(S.shop.piece_label)} Pieces · ${esc(p.name)}</h3>
    <form id="pipe-modal-form">
      <label>Number of Pieces / Rolls<input name="count" type="number" min="1" value="5" required /></label>
      <label>Length per Piece (${esc(p.unit)})<input name="length" type="number" step="any" min="0.5" value="${p.standard_length || 6}" required /></label>
      <div class="row" style="justify-content:flex-end;margin-top:12px">
        <button type="button" class="secondary" onclick="closeModal()">Cancel</button>
        <button>Add Pieces</button>
      </div>
    </form>`);
  $('pipe-modal-form').onsubmit = async e => {
    e.preventDefault();
    try { await api('pipe-segments', { action: 'add', ...formObj(e.target), product_id: pid }); closeModal(); toast('Pieces added!'); await refresh(); }
    catch (err) { toast(err.message, true); }
  };
}

async function markSegmentScrap(segId) {
  if (!confirm('Mark this leftover piece as scrap wastage and deduct from available stock?')) return;
  try { await api('pipe-segments', { action: 'scrap', segment_id: segId }); toast('Marked as scrap & logged in Wastage'); await refresh(); }
  catch (err) { toast(err.message, true); }
}

async function runPipeSimulator() {
  const pid = Number($('sim-pipe-prod').value);
  const len = Number($('sim-pipe-len').value);
  try {
    const res = await api('pipe-cut-preview', { product_id: pid, length: len });
    if (!res.ok) { $('sim-pipe-out').innerHTML = `<span class="badge danger">${esc(res.error)}</span>`; return; }
    const barsHtml = res.cuts.map(c => {
      const tot = Math.max(c.before_length, 0.01);
      const cutPct = Math.round((c.cut_length / tot) * 100);
      const remPct = Math.max(0, 100 - cutPct);
      const isScrap = c.new_status === 'scrap';
      return `<div style="margin-top:8px">
        <small><b>Piece #${c.segment_id}</b> (Available: ${c.before_length}m -> Cut ${c.cut_length}m, Remaining ${c.after_length}m [${esc(c.new_status)}])</small>
        <div class="pipe-bar" style="margin-top:4px">
          <div class="pipe-sold" style="width:${cutPct}%" title="Sold: ${c.cut_length}m"></div>
          ${remPct > 0 ? `<div class="${isScrap ? 'pipe-scrap' : 'pipe-reuse'}" style="width:${remPct}%" title="Leftover: ${c.after_length}m"></div>` : ''}
        </div>
      </div>`;
    }).join('');
    $('sim-pipe-out').innerHTML = `<div style="padding:12px;background:var(--brand-soft);border-radius:10px">
      <b>Best-Fit Recommendation:</b> ${esc(res.recommendation)}
      ${barsHtml}
    </div>`;
  } catch (err) { toast(err.message, true); }
}

async function receivePO(poId) {
  try { await api('purchase/receive', { id: poId }); toast('Purchase order received into inventory!'); await refresh(); }
  catch (err) { toast(err.message, true); }
}

async function archiveProduct(id) {
  if (!confirm('Archive this product from active catalog?')) return;
  try { await api('archive', { id }); toast('Product archived'); await refresh(); }
  catch (err) { toast(err.message, true); }
}

function openRepayModal(cid) {
  const c = S.customers.find(x => x.id === cid);
  showModal(`
    <h3>Record Khata Payment · ${esc(c.name)}</h3>
    <p class="muted">Pending Balance: <b>${rs(c.balance)}</b></p>
    <form id="repay-form">
      <label>Payment Amount (₹)<input name="amount" type="number" step="any" min="0.01" max="${(c.balance / 100).toFixed(2)}" value="${(c.balance / 100).toFixed(2)}" required /></label>
      <label>Note<input name="note" value="Payment received" /></label>
      <div class="row" style="justify-content:flex-end;margin-top:12px">
        <button type="button" class="secondary" onclick="closeModal()">Cancel</button>
        <button>Record Payment</button>
      </div>
    </form>`);
  $('repay-form').onsubmit = async e => {
    e.preventDefault();
    try { await api('repay', { id: cid, ...formObj(e.target) }); closeModal(); toast('Payment recorded!'); await refresh(); }
    catch (err) { toast(err.message, true); }
  };
}

function filterWarrantyList() {
  const q = ($('war-search')?.value || '').toLowerCase();
  const today = new Date().toISOString().slice(0, 10);
  const rows = (S.warranties || []).filter(w =>
    (w.serial_no + ' ' + w.customer_phone + ' ' + w.customer_name + ' ' + (w.product_name || '') + ' ' + w.sale_id).toLowerCase().includes(q)
  ).map(w => {
    const active = w.expiry_date >= today;
    return [
      `<code>${esc(w.serial_no)}</code>`,
      `<b>${esc(w.product_name || 'Product')}</b><br/><small class="muted">Inv #${w.sale_id}</small>`,
      `${esc(w.customer_name)}<br/><small class="muted">${esc(w.customer_phone)}</small>`,
      `${esc(w.purchase_date)} -> <b>${esc(w.expiry_date)}</b>`,
      `<span class="badge ${active ? 'ok' : 'danger'}">${active ? 'Under Warranty' : 'Expired'}</span>`
    ];
  });
  $('war-table').innerHTML = renderTable(['Serial #', 'Product', 'Customer', 'Coverage', 'Status'], rows, 'No matching warranties found.');
}

function renderReturnItems() {
  const sid = Number($('ret-sale')?.value);
  const sale = S.sales.find(s => s.id === sid);
  if (!sale) { $('ret-items-box').innerHTML = ''; return; }
  const items = JSON.parse(sale.items || '[]');
  $('ret-items-box').innerHTML = renderTable(
    ['Item', 'Sold Qty', 'Return Qty'],
    items.map(i => [esc(i.name), `${i.qty} ${esc(i.unit)}`, `<input class="ret-qty-input" data-pid="${i.id}" type="number" step="any" min="0" max="${i.qty}" value="0" style="width:90px;padding:6px" />`])
  );
}

async function toggleEmployee(uid) {
  try { await api('employee/toggle', { id: uid }); toast('Employee status updated'); await refresh(); }
  catch (err) { toast(err.message, true); }
}

async function resetEmployeePw(uid) {
  const pw = prompt('Enter new password (minimum 8 characters):');
  if (!pw) return;
  try { await api('employee/reset-password', { id: uid, password: pw }); toast('Password updated!'); }
  catch (err) { toast(err.message, true); }
}

function filterTable(input) {
  const q = input.value.toLowerCase();
  input.closest('.panel').querySelectorAll('tbody tr').forEach(tr => {
    tr.style.display = tr.textContent.toLowerCase().includes(q) ? '' : 'none';
  });
}

/* ---------------- Floating AI Copilot Chatbot ---------------- */
function toggleCopilot(force) {
  chatOpen = typeof force === 'boolean' ? force : !chatOpen;
  renderCopilot();
  if (chatOpen) setTimeout(() => { const box = $('copilot-msgs'); if (box) box.scrollTop = box.scrollHeight; $('copilot-input')?.focus(); }, 30);
}

function formatMd(txt) {
  return esc(txt).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/\*(.+?)\*/g, '<em>$1</em>').replace(/\n/g, '<br/>');
}

function renderCopilot() {
  if (!S) { $('copilot-root').innerHTML = ''; return; }
  const defaultSuggestions = [
    'How much profit did I make today?',
    'Which products should I reorder?',
    'Who has pending payments?',
    ['Plumbing', 'Electrical', 'Fabric'].includes(S.type) ? 'Wastage summary' : (S.type === 'Electronics' ? 'Check warranty' : 'Expiry loss risk')
  ];
  const lastBot = [...chatMsgs].reverse().find(m => m.role === 'assistant');
  const chips = (lastBot && lastBot.suggestions && lastBot.suggestions.length) ? lastBot.suggestions : defaultSuggestions;

  $('copilot-root').innerHTML = `
    <button type="button" class="copilot-fab no-print" onclick="toggleCopilot()">
      ${chatOpen ? '✕ Close Copilot' : 'AI Copilot · ' + esc(lang.toUpperCase())}
    </button>
    ${chatOpen ? `
    <div class="copilot-drawer no-print">
      <div class="copilot-head">
        <div>
          <b style="font-size:14px">${esc(tLabel('copilotTitle'))}</b><br/>
          <small style="color:#a7f3d0">${esc(S.shop.name)} · EN / हिन्दी / ಕನ್ನಡ</small>
        </div>
        <div class="row" style="gap:6px">
          <button type="button" class="sm" style="background:rgba(255,255,255,0.16)" onclick="voiceSpeak=!voiceSpeak;renderCopilot()" title="Toggle voice read-aloud">${voiceSpeak ? '🔊' : '🔇'}</button>
          <button type="button" class="sm" style="background:rgba(255,255,255,0.16)" onclick="clearChat()">Clear</button>
        </div>
      </div>
      <div id="copilot-msgs" class="copilot-msgs">
        ${chatMsgs.length ? chatMsgs.map(m => `
          <div class="chat-bubble ${m.role}">
            <div>${formatMd(m.message)}</div>
            ${(m.cards && m.cards.length) ? `<div class="chat-cards">${m.cards.map(c => `<div class="chat-card"><small class="muted">${esc(c.title)}</small><b>${esc(c.metric)}</b><small>${esc(c.subtitle || '')}</small></div>`).join('')}</div>` : ''}
            ${m.action && m.action.navigate ? `<div style="margin-top:8px"><button type="button" class="sm" onclick="go('${esc(m.action.navigate)}')">Open ${esc(m.action.navigate)}</button></div>` : ''}
          </div>
        `).join('') : `
          <div class="chat-bubble assistant">
            Ask me anything about your live shop data in <b>English, हिन्दी, or ಕನ್ನಡ</b>!<br/>
            <small class="muted">Examples: "How much profit today?", "Which items to reorder?", "Wastage summary", "Cut 2m pipe".</small>
          </div>
        `}
      </div>
      <div class="chat-chips">
        ${chips.map(s => `<button type="button" class="chip-btn" onclick="sendChat(${JSON.stringify(s)})">${esc(s)}</button>`).join('')}
      </div>
      <form class="copilot-input" onsubmit="event.preventDefault();sendChat($('copilot-input').value)">
        <button type="button" class="secondary sm" onclick="startVoiceInput()" title="Voice input">🎤</button>
        <input id="copilot-input" placeholder="${esc(tLabel('copilotPlaceholder'))}" />
        <button type="submit" class="sm">Send</button>
      </form>
    </div>` : ''}`;
}

async function sendChat(text) {
  const q = (text || '').trim();
  if (!q) return;
  if ($('copilot-input')) $('copilot-input').value = '';
  chatMsgs.push({ role: 'user', message: q });
  renderCopilot();
  try {
    const res = await api('chat', { message: q, language: lang });
    chatMsgs.push({ role: 'assistant', message: res.reply, cards: res.cards || [], suggestions: res.suggestions || [], action: res.action || null });
    if (res.action && res.action.type === 'add_to_cart') {
      addCart(res.action.product_id, res.action.qty);
      page = 'Billing';
      renderApp();
    } else {
      renderCopilot();
    }
    const box = $('copilot-msgs');
    if (box) box.scrollTop = box.scrollHeight;
    if (voiceSpeak && window.speechSynthesis) {
      const utter = new SpeechSynthesisUtterance(res.reply.replace(/[*_`#]/g, ''));
      utter.lang = res.language === 'hi' ? 'hi-IN' : (res.language === 'kn' ? 'kn-IN' : 'en-IN');
      speechSynthesis.speak(utter);
    }
  } catch (err) { toast(err.message, true); }
}

async function clearChat() { await api('chat/clear', {}); chatMsgs = []; renderCopilot(); }

function startVoiceInput() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) return toast('Voice input requires Chrome/Edge Web Speech API', true);
  const rec = new SR();
  rec.lang = lang === 'hi' ? 'hi-IN' : (lang === 'kn' ? 'kn-IN' : 'en-IN');
  rec.onresult = e => { sendChat(e.results[0][0].transcript); };
  rec.onerror = () => toast('Voice recognition cancelled or unavailable', true);
  rec.start();
  toast('Listening (' + rec.lang + ')...');
}

refresh().catch(() => renderLanding());
