/* AegisReview dashboard — views, routing, interactions. */
(() => {
  const state = {
    view: 'dashboard',
    scans: [],
    projects: [],
    stats: null,
    rules: null,
    currentScan: null,
    filters: { severity: 'all', q: '', showTriage: 'open' },
    authMode: 'login',
    resetToken: '',
    authRole: 'user',
  };

  const view = () => document.getElementById('view');
  const $ = (sel) => document.querySelector(sel);

  const PAGES = {
    onboarding: ['Set up your account', 'Two short steps — you can skip anything optional'],
    dashboard: ['Overview', 'Security posture across your projects'],
    developer: ['Developer workspace', 'Assigned projects, findings and remediation'],
    support: ['Support desk', 'Ticket queue, user requests and status updates'],
    scan: ['New scan', 'Paste code, drop a file, or upload a repository archive'],
    findings: ['Findings', 'Every issue from your scans, with remediation'],
    projects: ['Projects', 'Group scans by application'],
    reports: ['Reports', 'Generated report history and downloads'],
    tickets: ['Support tickets', 'Raise a request or — for support staff — work the queue'],
    reviews: ['Human reviews', 'Real developer verification of scan findings — requested, assigned, completed'],
    chat: ['Project chat', 'Message the developer assigned to your project — history and unread indicators'],
    notifications: ['Notifications', 'Analysis results and ticket updates'],
    admin: ['Admin console', 'Users, roles, projects, activity, reports and platform statistics'],
    profile: ['My profile', 'Update your name, phone and bio'],
    rules: ['Rule catalog', 'What the engine detects and why'],
    api: ['API & CI', 'Automate Aegis in your pipeline'],
    apikeys: ['API Keys', 'Keys and usage for the v1 API'],
    aiprovider: ['AI Provider Configuration', 'Bring your own API key to enable AI-assisted security reviews'],
    aisupport: ['AI configuration support', "Troubleshoot users' AI provider setups with sanitized diagnostics"],
    help: ['Help & guide', 'Getting started, severity levels, reports and support'],
  };

  /* ------------------------------------------------------------------ *
   * role-based navigation & URL routing
   *  - every role gets its own sidebar and landing route (/app/<slug>)
   *  - go() refuses cross-role views: changing the URL cannot escape RBAC
   * ------------------------------------------------------------------ */
  const ICONS = {
    grid: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
    scan: '<path d="M3 7V4h3M21 7V4h-3M3 17v3h3M21 17v3h-3"/><circle cx="12" cy="12" r="3.2"/>',
    chat: '<path d="M21 12a8 8 0 0 1-8 8H5l-2 2V12a8 8 0 0 1 8-8h2a8 8 0 0 1 8 8Z"/><path d="M9 11h6M9 14h4"/>',
    send: '<path d="M22 2 11 13"/><path d="M22 2 15 22l-4-9-9-4z"/>',
    alert: '<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.9 2.6 17a2 2 0 0 0 1.7 3h15.4a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/>',
    folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/>',
    ticket: '<path d="M4 5h16v6a2 2 0 0 0 0 4v4H4v-4a2 2 0 0 0 0-4V5z"/><path d="M12 8v8" stroke-dasharray="2 3"/>',
    shield: '<path d="M12 3 5 6v5.5c0 4.4 2.9 8.2 7 9.5 4.1-1.3 7-5.1 7-9.5V6l-7-3z"/>',
    list: '<path d="M4 5h16M4 12h16M4 19h10"/>',
    code: '<path d="m8 9-3 3 3 3M16 9l3 3-3 3M13.5 5l-3 14"/>',
    file: '<path d="M14 3v5h5"/><path d="M6 2h8l6 6v12a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1z"/>',
    bell: '<path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
    desk: '<path d="M4 5h16v10H4z"/><path d="M8 19h8M12 15v4"/>',
    book: '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 19a2 2 0 0 1 2-2h13"/>',
    key: '<path d="m21 2-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0 3 3L22 7l-3-3m-3.5 3.5L19 4"/>',
    bolt: '<path d="M13 2 4.5 13H11l-1 9 8.5-11H12l1-9z"/>',
    plug: '<path d="M9 3v6M15 3v6"/><path d="M6 9h12v3a6 6 0 0 1-12 0z"/><path d="M12 18v3"/>',
  };
  const navSvg = (name) =>
    `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${ICONS[name] || ''}</svg>`;

  const item = (view, label, icon) => ({ view, label, icon });

  /* sidebar contents per role — each role sees its own workspace */
  const ROLE_NAV = {
    admin: [
      { group: 'Platform', items: [item('admin', 'Admin console', 'shield')] },
      { group: 'Workspace', items: [
        item('dashboard', 'Overview', 'grid'),
        item('scan', 'New scan', 'scan'),
        item('findings', 'Findings', 'alert'),
        item('projects', 'Projects', 'folder'),
        item('tickets', 'Tickets', 'ticket'),
        item('aisupport', 'AI config tickets', 'plug'),
        item('reviews', 'Human reviews', 'shield'),
      ] },
      { group: 'AI', items: [item('aiprovider', 'AI Provider', 'bolt')] },
      { group: 'Reference', items: [
        item('rules', 'Rule catalog', 'list'),
        item('api', 'API & CI', 'code'),
        item('apikeys', 'API Keys', 'key'),
        item('help', 'Help & guide', 'book'),
      ] },
    ],
    user: [
      { group: 'Workspace', items: [
        item('dashboard', 'Overview', 'grid'),
        item('scan', 'New scan', 'scan'),
        item('findings', 'Findings', 'alert'),
        item('projects', 'Projects', 'folder'),
        item('reports', 'Reports', 'file'),
        item('tickets', 'Support tickets', 'ticket'),
        item('reviews', 'Human reviews', 'shield'),
        item('chat', 'Project chat', 'chat'),
      ] },
      { group: 'AI', items: [item('aiprovider', 'AI Provider', 'bolt')] },
      { group: 'Reference', items: [
        item('rules', 'Rule catalog', 'list'),
        item('api', 'API & CI', 'code'),
        item('apikeys', 'API Keys', 'key'),
        item('help', 'Help & guide', 'book'),
      ] },
    ],
    developer: [
      { group: 'Workspace', items: [
        item('developer', 'My dashboard', 'grid'),
        item('projects', 'Assigned projects', 'folder'),
        item('findings', 'Findings', 'alert'),
        item('tickets', 'Assigned tickets', 'ticket'),
        item('aisupport', 'AI config support', 'plug'),
        item('reviews', 'Review queue', 'shield'),
        item('chat', 'Project chat', 'chat'),
      ] },
      { group: 'AI', items: [item('aiprovider', 'AI Provider', 'bolt')] },
      { group: 'Reference', items: [
        item('rules', 'Rule catalog', 'list'),
        item('api', 'API & CI', 'code'),
        item('apikeys', 'API Keys', 'key'),
        item('help', 'Help & guide', 'book'),
      ] },
    ],
    support: [
      { group: 'Workspace', items: [
        item('support', 'Ticket desk', 'desk'),
        item('tickets', 'All tickets', 'ticket'),
        item('aisupport', 'AI config tickets', 'plug'),
        item('reviews', 'Human reviews', 'shield'),
        item('notifications', 'Notifications', 'bell'),
      ] },
      { group: 'AI', items: [item('aiprovider', 'AI Provider', 'bolt')] },
      { group: 'Reference', items: [
        item('rules', 'Rule catalog', 'list'),
        item('api', 'API & CI', 'code'),
        item('apikeys', 'API Keys', 'key'),
        item('help', 'Help & guide', 'book'),
      ] },
    ],
  };

  /* The Super Admin gets the full admin surface (the server still enforces
     every permission; this only decides what the SPA renders/links to). */
  ROLE_NAV.super_admin = ROLE_NAV.admin;

  /* Utility views every role may open (profile button, bell, quick scan) —
     everything else must appear in that role's own sidebar. */
  const UTILITY_VIEWS = ['profile', 'notifications', 'scan', 'apikeys', 'aiprovider', 'onboarding'];
  const ROLE_HOME = { admin: 'admin', super_admin: 'admin', developer: 'developer', support: 'support', user: 'dashboard' };
  const SLUG = Object.fromEntries(Object.keys(PAGES).map(k => [k, k]));
  SLUG.dashboard = 'overview';
  SLUG.aiprovider = 'settings/ai-provider';
  SLUG.aisupport = 'ai-support';
  const UNSLUG = Object.fromEntries(Object.entries(SLUG).map(([k, v]) => [v, k]));

  const allowedViews = (role) => {
    const nav = (ROLE_NAV[role] || ROLE_NAV.user)
      .flatMap(g => g.items.map(i => i.view));
    return new Set([...nav, ...UTILITY_VIEWS]);
  };
  const roleOf = () => (AegisAPI.user() || {}).role || 'user';
  const homeView = (role) => ROLE_HOME[role] || 'dashboard';

  const SAMPLE = `import hashlib, pickle, sqlite3
from flask import Flask, request, send_file
import os

app = Flask(__name__)
app.secret_key = "s3cr3t"
conn = sqlite3.connect("shop.db")
UPLOADS = "/var/www/uploads"

@app.route("/login", methods=["POST"])
def login():
    email = request.form["email"]
    password = request.form["password"]
    cur = conn.cursor()
    cur.execute(f"SELECT * FROM users WHERE email = '{email}'")
    row = cur.fetchone()
    if row and row[2] == hashlib.md5(password.encode()).hexdigest():
        return {"ok": True, "user": row[0]}
    return {"ok": False}, 401

@app.route("/export")
def export():
    return send_file(os.path.join(UPLOADS, request.args["name"]))

@app.route("/import", methods=["POST"])
def restore():
    return {"restored": len(pickle.loads(request.data))}
`;

  /* ------------------------------------------------------------------ *
   * routing
   * ------------------------------------------------------------------ */
  function go(next, opts = {}) {
    const push = opts.push !== false;
    const role = roleOf();
    // RBAC guard: unknown or cross-role views fall back to the role home
    if (!PAGES[next] || !allowedViews(role).has(next)) next = homeView(role);
    state.view = next;
    if (next !== 'detail') state.lastList = next;
    const appEl = document.getElementById('app');
    if (appEl) appEl.classList.remove('rail-open');   // close mobile drawer
    document.querySelectorAll('.nav-item').forEach(el =>
      el.classList.toggle('active', el.dataset.view === next));
    const [title, sub] = PAGES[next];
    $('#page-title').textContent = title;
    $('#page-sub').textContent = sub;
    const path = `/app/${SLUG[next] || next}`;
    if (location.pathname !== path) {
      history[push ? 'pushState' : 'replaceState'](null, '', path);
    }
    render();
  }

  /* Translate the URL (path, with legacy #hash fallback) into a guarded view. */
  function routeFromLocation(push = false) {
    /* /admin is the admin-only entry URL: admins land on the Admin console,
       everyone else is bounced to their own workspace (the API enforces
       the same rule server-side — the admin endpoints return 403). */
    if (location.pathname === '/admin' || location.pathname.startsWith('/admin/')) {
      if (roleOf() === 'admin') {
        go('admin', { push });
      } else {
        go(homeView(roleOf()), { push });
        UI.toast('Admin access only — redirected to your workspace.', 'err');
      }
      return;
    }
    /* /settings/ai-provider is the documented entry URL for BYOK setup.
       Every signed-in role owns its own configuration, so no role bounce is
       needed here — the API scopes every call to the caller. */
    if (location.pathname === '/settings/ai-provider'
        || location.pathname.startsWith('/settings/ai-provider/')) {
      go('aiprovider', { push });
      return;
    }
    let seg = location.pathname.startsWith('/app')
      ? location.pathname.replace(/^\/app\/?/, '')
      : '';
    if (!seg && location.hash) {                    // legacy #view links
      const h = location.hash.replace('#', '');
      if (h.startsWith('scan/')) { openScan(h.slice(5)); return; }
      go(PAGES[h] ? h : homeView(roleOf()), { push: false });
      return;
    }
    if (seg.startsWith('scan/')) { openScan(seg.slice(5)); return; }
    if (seg.startsWith('review/')) { openReview(seg.slice(7)); return; }
    const viewId = UNSLUG[seg] || homeView(roleOf());
    go(viewId, { push });
  }

  async function render() {
    const host = view();
    host.innerHTML = `<div class="view">${UI.skeletonRows(6)}</div>`;
    try {
      if (state.view === 'onboarding') await renderOnboarding(host);
      else if (state.view === 'dashboard') await renderDashboard(host);
      else if (state.view === 'developer') await renderDeveloper(host);
      else if (state.view === 'support') await renderSupport(host);
      else if (state.view === 'reports') await renderReports(host);
      else if (state.view === 'scan') await renderScan(host);
      else if (state.view === 'findings') await renderFindings(host);
      else if (state.view === 'projects') await renderProjects(host);
      else if (state.view === 'tickets') await renderTickets(host);
      else if (state.view === 'reviews') await renderReviews(host);
      else if (state.view === 'chat') await renderChat(host);
      else if (state.view === 'notifications') await renderNotifications(host);
      else if (state.view === 'admin') await renderAdmin(host);
      else if (state.view === 'profile') await renderProfile(host);
      else if (state.view === 'rules') await renderRules(host);
      else if (state.view === 'api') renderApi(host);
      else if (state.view === 'apikeys') renderApiKeys(host);
      else if (state.view === 'aiprovider') await renderAiProvider(host);
      else if (state.view === 'aisupport') await renderAiSupport(host);
      else if (state.view === 'help') renderHelp(host);
    } catch (err) {
      host.innerHTML = `<div class="view">${UI.empty('Could not load this view', err.message)}</div>`;
    }
    animateStats();
  }

  /* Animated dashboard statistics: count stat values up from zero. */
  function animateStats() {
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    document.querySelectorAll('#view .stat-value').forEach(el => {
      const m = (el.textContent || '').match(/^(\d+)(.*)$/);
      if (!m) return;
      const target = parseInt(m[1], 10);
      const suffix = m[2] || '';
      if (!(target > 0)) return;
      const t0 = performance.now();
      const dur = 900;
      const step = (t) => {
        const p = Math.min((t - t0) / dur, 1);
        const eased = 1 - Math.pow(1 - p, 3);
        const shown = Math.round(target * eased);
        el.textContent = shown + suffix;
        if (p < 1) requestAnimationFrame(step);
      };
      el.textContent = '0' + suffix;
      requestAnimationFrame(step);
    });
  }

  /* ------------------------------------------------------------------ *
   * notifications bell
   * ------------------------------------------------------------------ */
  async function refreshBell() {
    try {
      const box = await AegisAPI.notifications(true);
      const el = document.getElementById('bell-count');
      if (!el) return;
      if (box.unread > 0) {
        el.style.display = 'inline-block';
        el.textContent = box.unread > 99 ? '99+' : box.unread;
      } else {
        el.style.display = 'none';
      }
    } catch { /* bell is best-effort */ }
    try {
      const chatU = await AegisAPI.chatUnread();
      const nav = document.querySelector('[data-view="chat"]');
      if (!nav) return;
      let b = nav.querySelector('.nav-badge');
      if (chatU.total_unread > 0) {
        if (!b) { b = document.createElement('span'); b.className = 'nav-badge badge'; b.style.setProperty('--sc', 'var(--accent)'); nav.appendChild(b); }
        b.textContent = chatU.total_unread > 9 ? '9+' : String(chatU.total_unread);
      } else if (b) b.remove();
    } catch { /* chat badge is best-effort */ }
  }

  /* ------------------------------------------------------------------ *
   * dashboard
   * ------------------------------------------------------------------ */
  function remediationBars(r) {
    r = r || { total: 0, open: 0, fixed: 0, ignored: 0, false_positive: 0 };
    if (!r.total) return '<div class="empty">No findings yet — run a scan to track remediation.</div>';
    const row = (label, n, color) => `<div class="bar-row"><span class="bar-count">${label}</span><div class="bar-track"><div class="bar-fill" style="width:${Math.round(100 * n / r.total)}%;background:${color}"></div></div><span class="bar-count">${n}</span></div>`;
    return row('Open', r.open, '#eab308') + row('Fixed', r.fixed, 'var(--good)') +
      row('Ignored', r.ignored, 'var(--text-mute)') + row('False positive', r.false_positive, 'var(--accent)');
  }

  async function renderDashboard(host) {
    const [stats, scans, projects] = await Promise.all([
      AegisAPI.stats(), AegisAPI.scans(20), AegisAPI.projects(),
    ]);
    state.stats = stats; state.scans = scans; state.projects = projects;

    const latest = scans[0];
    const c = stats.by_severity;
    const totalFindings = Object.values(c).reduce((a, b) => a + b, 0);
    const trendDelta = scans.length > 1 ? scans[0].score - scans[scans.length - 1].score : 0;

    const meNow = AegisAPI.user() || {};
    const devStatus = meNow.developer_request_status;
    let devNote = '';
    if (devStatus && devStatus !== 'approved') {
      try { devNote = (await AegisAPI.developerRequest())?.note || ''; } catch { devNote = ''; }
    }
    let devBanner = '';
    if (devStatus && devStatus !== 'approved') {
      const reasonSuffix = devNote ? ` Reason: ${UI.esc(devNote)}` : '';
      const map = {
        pending: ['⏳ Pending approval', 'Your developer access request is awaiting admin approval. Until approval, all developer-only surfaces stay locked — you can still scan your own projects.'],
        rejected: ['✖ Application not approved', 'Your developer access request was not approved.' + reasonSuffix + ' You can update your profile and resubmit from Settings.'],
        suspended: ['⛔ Developer access suspended', 'Your developer access has been temporarily suspended.' + reasonSuffix + ' You can still scan your own projects and use your normal account features.'],
        revoked: ['✖ Developer access revoked', 'Your developer access was revoked.' + reasonSuffix + ' You can apply again from Settings.'],
        info_required: ['ℹ Additional information required', 'The Super Admin asked for more details on your application — resubmit after updating your profile in Settings.'],
      }[devStatus] || ['Application', ''];
      const canResubmit = devStatus === 'rejected' || devStatus === 'info_required';
      devBanner = `<div class="panel dev-status-banner status-${devStatus}" data-dev-status="${devStatus}">
        <div><b>${map[0]}</b><div class="hint">${map[1]}</div>
        ${canResubmit ? '<button class="btn btn-ghost" id="dev-resubmit" style="margin-top:8px">Resubmit application</button>' : ''}</div></div>`;
    const resubmitBtn = host.querySelector('#dev-resubmit');
    if (resubmitBtn) resubmitBtn.addEventListener('click', async () => {
      try {
        const r = await AegisAPI.resubmitDeveloperRequest();
        UI.toast(r.detail || 'Application resubmitted', 'ok');
        renderDashboard(host);
      } catch (e) { UI.toast(e.message, 'err'); }
    });
    }
    host.innerHTML = `<div class="view">
      ${devBanner}
      <div class="grid g-hero">
        <div class="panel">
          <div class="panel-head"><h3>${UI.icon('shield', 15)} Latest scan</h3>
            <span class="sub">${latest ? UI.timeAgo(latest.created_at) : '—'}</span></div>
          <div class="panel-body" style="display:grid;place-items:center;gap:14px">
            ${UI.scoreRing(latest ? latest.score : 100, latest ? latest.grade : 'A+')}
            <div style="text-align:center">
              <div style="font-weight:650;font-size:14px;color:${verdictColor(latest ? latest.verdict : '')}">
                ${latest ? UI.esc(latest.verdict) : 'No scans yet'}</div>
              <div class="hint mt-8">${latest ? UI.esc(latest.target) : 'Run your first scan to get a score'}</div>
            </div>
            <div class="row" style="gap:6px;flex-wrap:wrap;justify-content:center">
              <span class="chip ${state.filters.showTriage === 'open' ? 'on' : ''}">${totalFindings} findings</span>
              <span class="chip">${stats.total_scans} scans</span>
              ${trendDelta !== 0 ? `<span class="chip" style="color:${trendDelta > 0 ? 'var(--good)' : 'var(--critical)'};border-color:${trendDelta > 0 ? 'var(--good)' : 'var(--critical)'}44">
                ${trendDelta > 0 ? '▲' : '▼'} ${Math.abs(trendDelta)} pts</span>` : ''}
            </div>
          </div>
        </div>

        <div class="grid" style="gap:16px">
          <div class="grid g-4">
            ${statTile('Scans run', stats.total_scans, `${stats.files_scanned} files analysed`, 'chart')}
            ${statTile('Findings', totalFindings, `all scans · ${c.critical || 0} critical`, 'alert', c.critical ? 'var(--critical)' : null)}
            ${statTile('Avg score', stats.avg_score, 'across all scans', 'shield')}
            ${statTile('Rules active', stats.rules_available, 'deterministic checks', 'bolt')}
          </div>

          <div class="panel">
            <div class="panel-head"><h3>${UI.icon('chart', 15)} Score trend</h3>
              <span class="sub">last ${stats.trend.length} scan${stats.trend.length === 1 ? '' : 's'}</span></div>
            <div class="panel-body tight">${UI.sparkline(stats.trend)}</div>
          </div>

          <div class="panel">
            <div class="panel-head"><h3>${UI.icon('check', 15)} Remediation progress</h3>
              <span class="sub">${stats.remediation ? stats.remediation.progress_pct : 0}% marked fixed</span></div>
            <div class="panel-body">${remediationBars(stats.remediation)}</div>
          </div>

          <div class="grid g-2">
            <div class="panel">
              <div class="panel-head"><h3>Severity mix</h3><span class="sub">all scans</span></div>
              <div class="panel-body">${UI.severityBars(c)}</div>
            </div>
            <div class="panel">
              <div class="panel-head"><h3>Top rules tripped</h3><span class="sub">all scans</span></div>
              <div class="panel-body tight">
                ${stats.top_rules.length ? stats.top_rules.slice(0, 4).map(r => `
                  <div class="list-row" style="padding:8px 4px;cursor:default">
                    <div class="lr-main">
                      <div class="lr-title" style="font-size:12.5px">${UI.esc(r.title)}</div>
                      <div class="lr-meta mono" style="font-size:10.5px">${UI.esc(r.rule_id)}</div>
                    </div>
                    <span class="bar-count">${r.count}</span>
                  </div>`).join('') : UI.empty('Nothing tripped yet')}
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="grid g-split mt-16">
        <div class="panel">
          <div class="panel-head"><h3>${UI.icon('clock', 15)} Recent scans</h3>
            <span class="sub">${scans.length} total</span></div>
          <div class="panel-body flush">
            ${scans.length ? scans.slice(0, 6).map(s => `
              <div class="list-row" data-scan="${s.id}">
                ${UI.scoreChip(s.score, s.grade)}
                <div class="lr-main">
                  <div class="lr-title">${UI.esc(s.target)}</div>
                  <div class="lr-meta">
                    ${s.n_critical ? `<span style="color:var(--critical)">${s.n_critical} critical</span> · ` : ''}
                    ${s.n_high ? `<span style="color:var(--high)">${s.n_high} high</span> · ` : ''}
                    ${s.files_scanned} files · ${UI.timeAgo(s.created_at)}
                  </div>
                </div>
                <span class="chev">${UI.icon('chev', 14)}</span>
              </div>`).join('') : UI.empty('No scans yet', 'Start with the New scan tab')}
          </div>
        </div>

        <div class="panel">
          <div class="panel-head"><h3>${UI.icon('folder', 15)} Projects</h3></div>
          <div class="panel-body flush">
            ${projects.length ? projects.slice(0, 5).map(p => `
              <div class="list-row" data-project="${p.id}">
                <div class="avatar">${UI.esc(p.name.slice(0, 2).toUpperCase())}</div>
                <div class="lr-main">
                  <div class="lr-title">${UI.esc(p.name)}</div>
                  <div class="lr-meta">${p.scan_count} scans · ${p.open_findings} open</div>
                </div>
                ${p.latest_score != null ? UI.scoreChip(p.latest_score, p.latest_grade) : '<span class="hint">—</span>'}
              </div>`).join('') : UI.empty('No projects', 'Group scans by app to track regressions')}
          </div>
        </div>
      </div>
    </div>`;

    host.querySelectorAll('[data-scan]').forEach(el =>
      el.addEventListener('click', () => openScan(el.dataset.scan)));
    host.querySelectorAll('[data-project]').forEach(el =>
      el.addEventListener('click', () => go('projects')));
  }

  /* verdict → colour: mirrors the engine's severity-based verdicts so the
     dashboard never paints a failing verdict green */
  const verdictColor = (v) => (
    { 'Block release': 'var(--critical)', 'Fix before merge': 'var(--high)',
      'Needs attention': 'var(--medium)' }[v] || 'var(--good)');

  function statTile(label, value, meta, iconName, color) {
    return `<div class="panel stat">
      <div class="row between"><span class="stat-label">${UI.esc(label)}</span>
        <span style="color:${color || 'var(--text-mute)'};opacity:.8">${UI.icon(iconName, 15)}</span></div>
      <div class="stat-value" style="${color ? `color:${color}` : ''}">${value}</div>
      <div class="stat-meta">${UI.esc(meta)}</div>
    </div>`;
  }

  /* ------------------------------------------------------------------ *
   * scan view
   * ------------------------------------------------------------------ */
  async function renderScan(host) {
    const rules = state.rules || (state.rules = await AegisAPI.rules().catch(() => []));
    const langCount = new Set(rules.flatMap(r => r.languages)).size;
    const langs = await AegisAPI.languages().catch(() => []);
    const langOptions = (sel) =>
      `<option value="">Auto-detect</option>` +
      langs.map(l => `<option value="${UI.esc(l.name)}" ${sel === l.name ? 'selected' : ''}>${UI.esc(l.name)}</option>`).join('');
    host.innerHTML = `<div class="view">
      <div class="grid g-split">
        <div class="panel">
          <div class="panel-head">
            <h3>${UI.icon('upload', 15)} Analyse code</h3>
            <div class="tabs" style="margin-left:auto">
              <button class="tab on" data-mode="paste">Paste</button>
              <button class="tab" data-mode="upload">File / ZIP</button>
              <button class="tab" data-mode="repo">Repository</button>
            </div>
          </div>
          <div class="panel-body">
            <div id="mode-paste">
              <div class="field">
                <div class="row between">
                  <label for="code">Source code</label>
                  <span class="hint">Ctrl/⌘ + Enter to scan</span>
                </div>
                <textarea id="code" class="input-mono" style="min-height:290px" spellcheck="false"
                  placeholder="Paste code here…">${UI.esc(SAMPLE)}</textarea>
              </div>
              <div class="grid g-2 mt-16">
                <div class="field"><label for="filename">Filename (drives language detection)</label>
                  <input id="filename" value="app/views.py" class="input-mono"></div>
                <div class="field"><label for="snippet-lang">Programming language</label>
                  <select id="snippet-lang">${langOptions('')}</select></div>
              </div>
              <div class="row mt-16">
                <button class="btn btn-primary" id="run-scan">${UI.icon('bolt', 14)} Run analysis</button>
                <button class="btn" id="load-sample">Load vulnerable sample</button>
                <span class="hint" style="margin-left:auto">Runs locally — nothing leaves your server</span>
              </div>
            </div>

            <div id="mode-repo" class="hide">
              <div class="field">
                <label for="repo-url">Public repository URL</label>
                <input id="repo-url" class="input-mono" placeholder="https://github.com/owner/repository" spellcheck="false">
                <div class="hint">Shallow-cloned, then analysed with all ${rules.length} rules. GitHub, GitLab, Bitbucket and Codeberg only.</div>
              </div>
              <div class="grid g-2 mt-16">
                <div class="field"><label>What happens</label>
                  <div class="hint" style="line-height:1.7">
                    1. URL validated against an allowlist<br>
                    2. <span class="mono" style="font-size:11px">git clone --depth 1</span>, symlinks disabled<br>
                    3. Tests, docs and vendored code excluded<br>
                    4. Shipped source analysed, clone deleted
                  </div>
                </div>
                <div class="field"><label>Limits</label>
                  <div class="hint" style="line-height:1.7">
                    60 MB / 12,000 files per repo<br>
                    90 s clone timeout<br>
                    10 repository scans per hour
                  </div>
                </div>
              </div>
              <div class="row mt-16">
                <button class="btn btn-primary" id="run-repo">${UI.icon('code', 14)} Clone &amp; analyse</button>
                <span class="hint" id="repo-status"></span>
              </div>
            </div>

            <div id="mode-upload" class="hide">
              <div class="dropzone" id="dropzone">
                ${UI.icon('upload', 30)}
                <div class="dz-title">Drop a file or .zip archive</div>
                <div class="dz-sub">Up to 5 MB per file · 25 MB per archive · node_modules excluded</div>
              </div>
              <input type="file" id="file-input" class="hide">
              <div class="grid g-2 mt-16">
                <div class="field"><label for="upload-lang">Programming language (single files)</label>
                  <select id="upload-lang">${langOptions('')}</select></div>
                <div class="field"><label>ZIP archives</label>
                  <div class="hint" style="line-height:1.6">Multi-language: every file is auto-detected. Selection applies to single-file uploads.</div></div>
              </div>
              <div class="row mt-16">
                <button class="btn btn-primary" id="browse">${UI.icon('folder', 14)} Choose file</button>
                <span class="hint" id="file-name"></span>
              </div>
            </div>
          </div>
        </div>

        <div class="grid" style="gap:16px;align-content:start">
          <div class="panel">
            <div class="panel-head"><h3>${UI.icon('shield', 15)} What gets checked</h3></div>
            <div class="panel-body">
              <div class="prose">${rules.length} deterministic rules across ${langCount} languages, mapped to CWE and OWASP Top 10. Every finding carries a data-flow trace when a value can be proven to flow from a request source into a dangerous sink.</div>
              <div class="sep"></div>
              <div class="row wrap" style="gap:6px">
                ${['SQLi', 'XSS', 'Command injection', 'Path traversal', 'Insecure deserialisation', 'Hardcoded secrets', 'Weak crypto', 'SSRF', 'XXE', 'IDOR', 'Open redirect', 'Buffer overflow', 'ReDoS', 'Zip-slip'].map(t => `<span class="chip" style="cursor:default">${t}</span>`).join('')}
              </div>
            </div>
          </div>
          <div class="panel">
            <div class="panel-head"><h3>${UI.icon('code', 15)} CLI equivalent</h3></div>
            <div class="panel-body">
              <div class="code-block" style="max-height:none"><div class="code-line"><span class="lc" style="color:var(--accent)">$</span><span class="lc" style="text-align:left;width:auto;padding-right:0">python -m aegis ./src --max-critical 0</span></div></div>
              <div class="hint mt-8">Same engine, same rules, exit code 1 on policy violation.</div>
            </div>
          </div>
        </div>
      </div>
    </div>`;

    host.querySelectorAll('[data-mode]').forEach(tab => tab.addEventListener('click', () => {
      host.querySelectorAll('[data-mode]').forEach(t => t.classList.toggle('on', t === tab));
      const mode = tab.dataset.mode;
      for (const m of ['paste', 'upload', 'repo']) {
        host.querySelector(`#mode-${m}`).classList.toggle('hide', m !== mode);
      }
    }));

    const repoBtn = host.querySelector('#run-repo');
    repoBtn.addEventListener('click', async () => {
      const url = host.querySelector('#repo-url').value.trim();
      if (!url) return UI.toast('Paste a repository URL first', 'err');
      const status = host.querySelector('#repo-status');
      repoBtn.disabled = true;
      repoBtn.innerHTML = `<span class="spinner"></span> Cloning…`;
      status.textContent = 'Cloning — this can take a few seconds.';
      try {
        const scan = await AegisAPI.scanRepo(url);
        UI.toast(`Scanned ${scan.files_scanned} files — score ${scan.score}/100`, 'ok');
        openScan(scan.id);
      } catch (e) {
        status.textContent = e.message;
        UI.toast(e.message, 'err');
        repoBtn.disabled = false;
        repoBtn.innerHTML = `${UI.icon('code', 14)} Clone &amp; analyse`;
      }
    });

    const runBtn = host.querySelector('#run-scan');
    runBtn.addEventListener('click', async () => {
      const code = host.querySelector('#code').value;
      const filename = host.querySelector('#filename').value || 'snippet.py';
      const language = host.querySelector('#snippet-lang').value || null;
      if (!code.trim()) return UI.toast('Paste some code first', 'err');
      runBtn.disabled = true;
      runBtn.innerHTML = `<span class="spinner"></span> Analysing…`;
      try {
        const scan = await AegisAPI.scanSnippet(code, filename, language);
        UI.toast(`Scan complete — ${scan.n_critical + scan.n_high + scan.n_medium + scan.n_low} findings`, scan.n_critical ? 'err' : 'ok');
        refreshBell();
        openScan(scan.id);
      } catch (e) {
        UI.toast(e.message, 'err');
        runBtn.disabled = false;
        runBtn.innerHTML = `${UI.icon('bolt', 14)} Run analysis`;
      }
    });

    host.querySelector('#load-sample').addEventListener('click', () => {
      host.querySelector('#code').value = SAMPLE;
      host.querySelector('#filename').value = 'app/views.py';
      UI.toast('Loaded a deliberately vulnerable Flask sample');
    });

    host.querySelector('#code').addEventListener('keydown', (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') runBtn.click();
    });

    const dz = host.querySelector('#dropzone');
    const fileInput = host.querySelector('#file-input');
    host.querySelector('#browse').addEventListener('click', () => fileInput.click());
    dz.addEventListener('click', () => fileInput.click());
    ['dragenter', 'dragover'].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.add('over'); }));
    ['dragleave', 'drop'].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.remove('over'); }));
    dz.addEventListener('drop', e => { if (e.dataTransfer.files.length) uploadFile(e.dataTransfer.files[0]); });
    fileInput.addEventListener('change', () => { if (fileInput.files.length) uploadFile(fileInput.files[0]); });

    async function uploadFile(file) {
      host.querySelector('#file-name').textContent = `${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
      const language = host.querySelector('#upload-lang')?.value || null;
      const isZip = (file.name || '').toLowerCase().endsWith('.zip');
      if (state.backgroundJobs && isZip) {
        // queued flow: upload → job → progress → result (master-prompt §D)
        UI.toast(`${file.name} queued for background scanning…`);
        try {
          const job = await AegisAPI.scanUploadJob(file);
          UI.toast(`Scan queued (${String(job.id).slice(0, 8)}) — you can keep working; results open automatically`, 'ok');
          pollScanJob(job.id);
        } catch (e) { UI.toast(e.message, 'err'); }
        return;
      }
      UI.toast(`Analysing ${file.name}…`);
      try {
        const scan = await AegisAPI.scanUpload(file, null, language);
        UI.toast(`Scan complete — score ${scan.score}/100`, 'ok');
        refreshBell();
        openScan(scan.id);
      } catch (e) { UI.toast(e.message, 'err'); }
    }

    function pollScanJob(jobId, attempt = 0) {
      if (attempt > 300) return UI.toast('Background scan timed out — check Scan history', 'err');
      setTimeout(async () => {
        try {
          const job = await AegisAPI.job(jobId);
          if (job.status === 'completed' && job.scan_id) {
            UI.toast('Background scan complete', 'ok');
            refreshBell();
            openScan(job.scan_id);
          } else if (job.status === 'dead') {
            UI.toast(`Background scan failed after ${job.attempts} attempts: ${job.error || 'unknown error'}`, 'err');
          } else {
            const label = job.status === 'running' ? 'scanning…' : 'waiting in queue…';
            const el = host.querySelector('#file-name');
            if (el) el.textContent = `${el.dataset.name || ''} ${label}`.trim();
            pollScanJob(jobId, attempt + 1);
          }
        } catch (e) { UI.toast(e.message, 'err'); }
      }, 2000);
    }
  }

  /* ------------------------------------------------------------------ *
   * scan detail
   * ------------------------------------------------------------------ */
  async function openScan(id) {
    state.view = 'detail';
    document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active'));
    $('#page-title').textContent = 'Scan result';
    $('#page-sub').textContent = 'Loading…';
    const scanPath = `/app/scan/${id}`;
    if (location.pathname !== scanPath) history.pushState(null, '', scanPath);
    const host = view();
    host.innerHTML = `<div class="view">${UI.skeletonRows(6)}</div>`;
    try {
      const scan = await AegisAPI.scan(id);
      state.currentScan = scan;
      renderScanDetail(host, scan);
    } catch (e) {
      host.innerHTML = `<div class="view">${UI.empty('Scan not found', e.message)}</div>`;
    }
  }


  /* ------------------------------------------------------------------ *
   * Human developer review (Layer C)
   * Users request verification of their own scans; the ASSIGNED Developer
   * records verdicts; admins route work. Automated and AI output can never
   * mark itself verified — only a developer verdict can.
   * ------------------------------------------------------------------ */
  /* ------------------------------------------------------------------ *
   * Project chat — user <-> assigned developer (master prompt §7).
   * Persisted server-side; unread indicators from /api/chat/unread;
   * participants only (owner / assigned developer / platform admin).
   * ------------------------------------------------------------------ */
  async function renderChat(host) {
    const role = roleOf();
    let unread = { projects: [], total_unread: 0 };
    try { unread = await AegisAPI.chatUnread(); }
    catch (e) { host.innerHTML = `<div class="view">${UI.empty('Chat unavailable', e.message)}</div>`; return; }
    const projects = unread.projects || [];
    if (state.chatProject == null || !projects.some(p => p.project_id === state.chatProject)) {
      state.chatProject = projects.length ? projects[0].project_id : null;
    }

    const intro = role === 'developer'
      ? 'Conversations on projects assigned to you. Messages from users arrive here; verdicts stay on the review threads.'
      : 'Ask the developer assigned to your project about findings and fixes. Chat is project-scoped — only you and your assigned developer can read it.';

    host.innerHTML = `<div class="view">
      <div class="grid g-3">
        ${statTile('Conversations', projects.length, role === 'developer' ? 'assigned projects' : 'your projects', 'chat')}
        ${statTile('Unread messages', unread.total_unread, 'awaiting you', 'bell', unread.total_unread ? 'var(--accent)' : null)}
        ${statTile('Participants', 2, 'you + assigned developer', 'shield')}
      </div>
      <div class="grid mt-16" style="grid-template-columns:280px 1fr;gap:16px;align-items:start" id="chat-grid">
        <div class="panel">
          <div class="panel-head"><h3>Conversations</h3><span class="sub">${projects.length}</span></div>
          <div class="panel-body flush">
            ${projects.length ? projects.map(p => `
              <div class="list-row" data-chat-project="${p.project_id}" style="cursor:pointer">
                <div class="lr-main">
                  <div class="lr-title">${UI.esc(p.project_name)}</div>
                  <div class="lr-meta hint">${p.unread ? p.unread + ' unread' : 'up to date'}</div>
                </div>
                ${p.unread ? `<span class="badge" style="--sc:var(--accent)">${p.unread}</span>` : ''}
              </div>`).join('') : UI.empty('No conversations yet', intro)}
          </div>
        </div>
        <div class="panel">
          <div class="panel-head"><h3 id="chat-title">Select a conversation</h3>
            <span class="sub" id="chat-state"></span></div>
          <div class="panel-body flush" id="chat-thread" style="min-height:220px">${UI.skeletonRows(4)}</div>
          <div class="panel-body" id="chat-composer"></div>
        </div>
      </div>
      <div class="hint mt-8">${UI.esc(intro)}</div>
    </div>`;

    const grid = host.querySelector('#chat-grid');
    if (window.matchMedia('(max-width: 860px)').matches) {
      grid.style.gridTemplateColumns = '1fr';
    }

    const loadThread = async () => {
      const pid = state.chatProject;
      if (!pid) { host.querySelector('#chat-thread').innerHTML = UI.empty('No conversation selected', intro); return; }
      const meta = projects.find(p => p.project_id === pid);
      host.querySelector('#chat-title').textContent = meta ? meta.project_name : 'Conversation';
      const stateEl = host.querySelector('#chat-state');
      stateEl.textContent = 'loading…';
      try {
        const data = await AegisAPI.projectMessages(pid);
        const thread = host.querySelector('#chat-thread');
        thread.innerHTML = data.messages.length ? data.messages.map(m => `
          <div class="list-row" style="cursor:default;align-items:flex-start">
            <div class="lr-main">
              <div class="lr-title" style="font-size:12.5px">${UI.esc(m.sender_name || m.sender_role)}
                <span class="badge" style="--sc:var(--text-mute)">${m.sender_role === 'developer' ? 'Developer' : m.sender_role === 'user' ? 'Project owner' : 'Staff'}</span>
                ${m.read_at ? '' : '<span class="badge" style="--sc:var(--accent)">unread</span>'}</div>
              <div class="lr-meta">${UI.esc(m.body)}</div>
              <div class="lr-meta hint">${UI.timeAgo(m.created_at)}</div>
            </div>
          </div>`).join('') : UI.empty('No messages yet', 'Say hello — the conversation stays on this project');
        stateEl.textContent = `${data.messages.length} messages`;
        const composer = host.querySelector('#chat-composer');
        composer.innerHTML = `
          <label class="field"><span>Message</span>
            <textarea id="chat-msg" rows="2" placeholder="Write a message…"></textarea></label>
          <div class="row mt-8"><button class="btn btn-primary btn-sm" id="chat-send">Send</button></div>`;
        composer.querySelector('#chat-send').addEventListener('click', async () => {
          const body = (composer.querySelector('#chat-msg').value || '').trim();
          if (!body) { UI.toast('Write a message first', 'err'); return; }
          const btn = composer.querySelector('#chat-send');
          btn.disabled = true;
          try {
            await AegisAPI.sendProjectMessage(pid, body);
            UI.toast('Message sent', 'ok');
            loadThread();
          } catch (e) { UI.toast(e.message, 'err'); btn.disabled = false; }
        });
      } catch (e) {
        host.querySelector('#chat-thread').innerHTML = UI.empty('Could not load conversation', e.message);
        stateEl.textContent = '';
      }
    };

    host.querySelectorAll('[data-chat-project]').forEach(el =>
      el.addEventListener('click', () => { state.chatProject = el.dataset.chatProject; loadThread(); }));
    if (state.chatProject) loadThread();
    else host.querySelector('#chat-thread').innerHTML = UI.empty('No conversations yet', intro);
    refreshBell();
  }

  const REVIEW_TONE = {
    requested: 'var(--accent)',
    assigned: 'var(--accent)',
    under_review: 'var(--warning)',
    additional_info_required: 'var(--warning)',
    completed: 'var(--good)',
    cancelled: 'var(--text-mute)',
  };
  const VERDICT_TONE = {
    verified: 'var(--good)',
    false_positive: 'var(--text-mute)',
    needs_more_info: 'var(--warning)',
    not_reviewed: 'var(--text-mute)',
  };

  function reviewCard(r, opts = {}) {
    const tone = REVIEW_TONE[r.status] || 'var(--text-mute)';
    const prog = r.progress && r.progress.findings_total
      ? `<span class="hint">${r.progress.reviewed}/${r.progress.findings_total} findings judged · ` +
        `${r.progress.verified} verified · ${r.progress.false_positive} false positives</span>`
      : '';
    return `<div class="list-row" data-review="${r.id}" style="cursor:pointer;align-items:flex-start">
      <i class="sev-dot" style="background:${tone};flex:none;margin-top:7px"></i>
      <div class="lr-main">
        <div class="lr-title">${UI.esc(r.project_name || r.scan_target || 'Scan')}
          <span class="badge" style="--sc:${tone}">${UI.esc(r.status_label || r.status)}</span>
          ${r.scan_score != null ? UI.scoreChip(r.scan_score, r.scan_grade) : ''}</div>
        <div class="lr-meta">${UI.esc(r.question || 'No question provided')}</div>
        <div class="lr-meta hint">
          ${r.developer_name ? `Developer: ${UI.esc(r.developer_name)} · ` : ''}${UI.timeAgo(r.created_at)}
          ${prog ? ' · ' : ''}</div>${prog}
      </div>
      <span class="chev">${UI.icon('chev', 14)}</span>
    </div>`;
  }

  async function renderReviews(host) {
    const role = roleOf();
    const reviews = await AegisAPI.reviews();
    const isStaff = role === 'admin' || role === 'super_admin' || role === 'support';
    const isDev = role === 'developer';
    const intro = isDev
      ? 'Reviews assigned to you. Only you can record verdicts on them — being a Developer does not grant sight of anyone else\u2019s code.'
      : isStaff
        ? 'All review requests across the platform. Assign an active Developer to route work; verification itself stays with that Developer.'
        : 'Ask a real developer to verify the findings of one of your scans. Open a scan result and choose \u201cRequest human review\u201d.';

    const open = reviews.filter(r => r.is_open);
    const counts = {
      open: open.length,
      completed: reviews.filter(r => r.status === 'completed').length,
      verified: reviews.reduce((n, r) => n + ((r.progress && r.progress.verified) || 0), 0),
    };

    host.innerHTML = `<div class="view">
      <div class="grid g-3">
        ${statTile('Open reviews', counts.open, isDev ? 'assigned to you' : 'in flight', 'shield')}
        ${statTile('Completed', counts.completed, 'developer finished', 'check', counts.completed ? 'var(--good)' : null)}
        ${statTile('Findings verified', counts.verified, 'confirmed by a developer', 'alert', counts.verified ? 'var(--good)' : null)}
      </div>
      <div class="panel mt-16">
        <div class="panel-head"><h3>${UI.icon('shield', 15)} Review requests</h3>
          <span class="sub">${reviews.length} total</span></div>
        <div class="panel-body flush">
          ${reviews.length ? reviews.map(r => reviewCard(r)).join('')
            : UI.empty('No human reviews yet', intro)}
        </div>
      </div>
      <div class="hint mt-8">${UI.esc(intro)}</div>
    </div>`;

    host.querySelectorAll('[data-review]').forEach(el =>
      el.addEventListener('click', () => openReview(el.dataset.review)));
  }

  async function openReview(id) {
    state.view = 'review-detail';
    document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active'));
    $('#page-title').textContent = 'Human review';
    $('#page-sub').textContent = 'Loading…';
    const path = `/app/review/${id}`;
    if (location.pathname !== path) history.pushState(null, '', path);
    const host = view();
    host.innerHTML = `<div class="view">${UI.skeletonRows(6)}</div>`;
    try {
      const data = await AegisAPI.review(id);
      renderReviewDetail(host, data);
    } catch (e) {
      host.innerHTML = `<div class="view">${UI.empty('Review not found', e.message)}</div>`;
    }
  }

  function verdictForm(f) {
    const v = f.verdict || 'not_reviewed';
    return `<div class="verdict-box" data-verdict-box="${f.id}">
      <div class="section-label">Your verdict</div>
      <div class="row wrap" style="gap:6px">
        <button class="chip ${v === 'verified' ? 'on' : ''}" data-set-verdict="verified">Verified</button>
        <button class="chip ${v === 'false_positive' ? 'on' : ''}" data-set-verdict="false_positive">False positive</button>
        <button class="chip ${v === 'needs_more_info' ? 'on' : ''}" data-set-verdict="needs_more_info">Needs more info</button>
      </div>
      <label class="field mt-8"><span>Technical assessment — why this is / is not a real issue</span>
        <textarea data-v-notes rows="2" placeholder="Root cause, reachability, exploitability…">${UI.esc(f.review_notes || '')}</textarea></label>
      <label class="field mt-8"><span>Recommendation for the user (beginner-friendly)</span>
        <textarea data-v-rec rows="2" placeholder="What to change, and how to check the fix…">${UI.esc(f.review_recommendation || '')}</textarea></label>
      <div class="row mt-8" style="gap:8px">
        <button class="btn btn-primary btn-sm" data-save-verdict="${f.id}">Save verdict</button>
        <span class="hint" data-reviewed-at>${f.reviewed_at ? 'Recorded ' + UI.timeAgo(f.reviewed_at) + (f.reviewed_by_name ? ' by ' + UI.esc(f.reviewed_by_name) : '') : ''}</span>
      </div>
    </div>`;
  }

  function reviewFindingRow(f, viewer) {
    const tone = VERDICT_TONE[f.verdict] || 'var(--text-mute)';
    const vBadge = f.verdict && f.verdict !== 'not_reviewed'
      ? `<span class="badge" style="--sc:${tone}">${UI.esc(f.verdict_label)}</span>` : '';
    const code = f.code != null
      ? `<div class="code-block"><div class="code-line hit"><span class="ln">${f.line}</span><span class="lc">${UI.esc(f.code)}</span></div></div>`
      : '';
    return `<div class="finding sev-${f.severity}" data-finding="${f.id}">
      <div class="finding-head">
        <span class="chev">${UI.icon('chev', 14)}</span>
        <div class="fh-main">
          <div class="fh-title">${UI.esc(f.title)} ${UI.sevBadge(f.severity)} ${vBadge}
            <span class="badge" style="--sc:var(--text-mute)">${UI.esc(f.verification_label)}</span></div>
          <div class="fh-meta">
            <span class="fh-loc">${UI.esc(f.file)}:${f.line}</span>
            <span class="mono">${UI.esc(f.rule_id)}</span>
            ${f.source_label === 'Dependency analysis' ? '<span class="badge" style="--sc:var(--text-mute)">Dependency analysis</span>' : '<span class="hint">Static scanner</span>'}
          </div>
        </div>
      </div>
      <div class="finding-body">
        ${code}
        <div class="section-label">Why it matters</div>
        <div class="prose">${UI.rich(f.why)}</div>
        <div class="section-label">How to fix it</div>
        <div class="prose">${UI.rich(f.fix_hint)}</div>
        ${viewer.can_verify ? verdictForm(f) : (f.review_notes
          ? `<div class="section-label">Developer assessment</div><div class="prose">${UI.rich(f.review_notes)}</div>
             ${f.review_recommendation ? `<div class="section-label">Recommendation</div><div class="prose">${UI.rich(f.review_recommendation)}</div>` : ''}`
          : '')}
      </div>
    </div>`;
  }

  function messageRow(m) {
    const who = m.author_name || m.author_role;
    const roleTag = m.author_role === 'developer' ? 'Developer'
      : m.author_role === 'user' ? 'Requester' : 'Staff';
    return `<div class="list-row" style="cursor:default;align-items:flex-start">
      <div class="lr-main">
        <div class="lr-title" style="font-size:12.5px">${UI.esc(who)}
          <span class="badge" style="--sc:var(--text-mute)">${roleTag}</span>
          ${m.is_internal ? '<span class="badge" style="--sc:var(--warning)">internal note</span>' : ''}</div>
        <div class="lr-meta">${UI.esc(m.body)}</div>
        <div class="lr-meta hint">${UI.timeAgo(m.created_at)}</div>
      </div>
    </div>`;
  }

  function renderReviewDetail(host, d) {
    const tone = REVIEW_TONE[d.status] || 'var(--text-mute)';
    const viewer = d.viewer || {};
    const open = d.is_open;
    const prog = d.progress || { findings_total: 0, reviewed: 0, verified: 0, false_positive: 0 };

    const devActions = [];
    if (viewer.can_verify && open) {
      if (d.status === 'assigned') devActions.push('<button class="btn btn-sm" id="rv-start">Start review</button>');
      if (d.status === 'under_review') devActions.push('<button class="btn btn-sm" id="rv-info">Request more info</button>');
      if (['under_review', 'additional_info_required', 'reopened'].includes(d.status))
        devActions.push('<button class="btn btn-sm" id="rv-fix-suggested">Fix Suggested</button>');
      if (['fix_submitted', 'reopened'].includes(d.status))
        devActions.push('<button class="btn btn-sm" id="rv-verify">Start verification</button>');
      if (['fix_submitted', 'verification_in_progress'].includes(d.status)) {
        devActions.push('<button class="btn btn-sm btn-primary" id="rv-resolve">Resolve</button>');
        devActions.push('<button class="btn btn-sm btn-ghost" id="rv-reopen">Reopen</button>');
      }
      if (!['fix_suggested', 'fix_submitted', 'verification_in_progress'].includes(d.status))
        devActions.push('<button class="btn btn-sm btn-primary" id="rv-complete">Complete review</button>');
    }
    if (viewer.is_requester && open && ['fix_suggested', 'additional_info_required'].includes(d.status))
      devActions.push('<button class="btn btn-sm btn-primary" id="rv-fix-submitted">I submitted the fix</button>');
    const adminActions = [];
    if (!viewer.is_requester && (roleOf() === 'admin' || roleOf() === 'support') && open && !d.assigned_developer_id) {
      adminActions.push(`<select id="rv-dev" class="input" style="max-width:220px"><option value="">Select developer…</option></select>
        <button class="btn btn-sm" id="rv-assign" disabled>Assign</button>`);
    }
    const requesterActions = viewer.is_requester && open
      ? '<button class="btn btn-sm btn-ghost" id="rv-cancel">Cancel request</button>' : '';

    host.innerHTML = `<div class="view">
      <div class="row between wrap" style="margin-bottom:16px">
        <button class="btn btn-sm btn-ghost" id="back">${UI.icon('chev', 13)} Back</button>
        <div class="row wrap" style="gap:7px">${devActions.join('')}${adminActions.join('')}${requesterActions}</div>
      </div>

      <div class="panel">
        <div class="panel-head"><h3>${UI.icon('shield', 15)} ${UI.esc(d.project_name || d.scan_target || 'Scan')}</h3>
          <span class="badge" style="--sc:${tone}">${UI.esc(d.status_label)}</span></div>
        <div class="panel-body">
          <div class="prose">${d.question ? UI.rich(d.question) : '<span class="hint">No question provided.</span>'}</div>
          <div class="grid g-3 mt-16">
            ${statTile('Findings', prog.findings_total, 'in this scan', 'list')}
            ${statTile('Judged', prog.reviewed, 'by the developer', 'check', prog.reviewed ? 'var(--accent)' : null)}
            ${statTile('Verified', prog.verified, prog.false_positive + ' false positive' + (prog.false_positive === 1 ? '' : 's'), 'alert', prog.verified ? 'var(--good)' : null)}
          </div>
          <div class="hint mt-8">Scan target: ${UI.esc(d.scan_target || '—')}
            ${d.developer_name ? ` · Developer: ${UI.esc(d.developer_name)}` : ' · Not yet assigned'}</div>
          ${d.developer_summary ? `<div class="section-label mt-16">Developer summary</div><div class="prose">${UI.rich(d.developer_summary)}</div>` : ''}
        </div>
      </div>

      <div class="panel mt-16">
        <div class="panel-head"><h3>Findings under review</h3>
          <span class="sub">${viewer.can_verify ? 'record a verdict for each' : 'verdicts appear as the developer records them'}</span></div>
        <div class="panel-body flush">
          ${(d.findings || []).length ? d.findings.map(f => reviewFindingRow(f, viewer)).join('')
            : UI.empty('No findings on this scan', 'Nothing to verify — the scan was clean')}
        </div>
      </div>

      <div class="panel mt-16">
        <div class="panel-head"><h3>Conversation</h3>
          <span class="sub">${(d.messages || []).length} messages</span></div>
        <div class="panel-body flush" id="rv-messages">
          ${(d.messages || []).length ? d.messages.map(messageRow).join('')
            : UI.empty('No messages yet', viewer.is_requester ? 'Ask the developer a question about this review' : 'Start the conversation with the requester')}
        </div>
        ${open ? `<div class="panel-body">
          <label class="field"><span>Message ${viewer.is_requester ? 'the developer' : 'the requester'}</span>
            <textarea id="rv-msg" rows="2" placeholder="Write a message…"></textarea></label>
          ${viewer.can_verify || roleOf() === 'admin' || roleOf() === 'support'
            ? '<label class="hint mt-8" style="display:flex;gap:7px;align-items:center;cursor:pointer"><input type="checkbox" id="rv-internal"> Internal note — hidden from the requester</label>' : ''}
          <div class="row mt-8"><button class="btn btn-primary btn-sm" id="rv-send">Send</button></div>
        </div>` : ''}
      </div>
    </div>`;

    $('#back').addEventListener('click', () => go(state.lastList || 'reviews'));
    host.querySelectorAll('.finding-head').forEach(head =>
      head.addEventListener('click', () => head.parentElement.classList.toggle('open')));

    const refresh = () => openReview(d.id);

    /* verdict chips within each finding */
    host.querySelectorAll('[data-verdict-box]').forEach(box => {
      box.querySelectorAll('[data-set-verdict]').forEach(chip =>
        chip.addEventListener('click', () => {
          box.querySelectorAll('[data-set-verdict]').forEach(c => c.classList.toggle('on', c === chip));
        }));
      const save = box.querySelector('[data-save-verdict]');
      if (save) save.addEventListener('click', async () => {
        const verdict = box.querySelector('[data-set-verdict].on')?.dataset.setVerdict;
        if (!verdict) { UI.toast('Choose a verdict first', 'err'); return; }
        try {
          await AegisAPI.recordVerdict(d.id, save.dataset.saveVerdict, {
            verdict,
            notes: box.querySelector('[data-v-notes]')?.value || '',
            recommendation: box.querySelector('[data-v-rec]')?.value || '',
          });
          UI.toast('Verdict recorded — attributed to you', 'ok');
          refresh();
        } catch (e) { UI.toast(e.message, 'err'); }
      });
    });

    const wire = (id, fn) => {
      const el = host.querySelector(id);
      if (el) el.addEventListener('click', fn);
    };
    wire('#rv-start', async () => { try { await AegisAPI.startReview(d.id); UI.toast('Review started', 'ok'); refresh(); } catch (e) { UI.toast(e.message, 'err'); } });
    wire('#rv-fix-suggested', async () => {
      const note = await UI.ask({ title: 'Fix suggested', label: 'What should the user change?', confirm: 'Mark Fix Suggested' });
      if (note === null) return;
      try { await AegisAPI.setReviewStatus(d.id, 'fix_suggested', note); UI.toast('Marked Fix Suggested', 'ok'); refresh(); }
      catch (e) { UI.toast(e.message, 'err'); }
    });
    wire('#rv-fix-submitted', async () => {
      const note = await UI.ask({ title: 'Fix submitted', label: 'What did you change?', confirm: 'Submit fix' });
      if (note === null) return;
      try { await AegisAPI.setReviewStatus(d.id, 'fix_submitted', note); UI.toast('Fix submitted — the developer will verify', 'ok'); refresh(); }
      catch (e) { UI.toast(e.message, 'err'); }
    });
    wire('#rv-verify', async () => { try { await AegisAPI.setReviewStatus(d.id, 'verification_in_progress'); UI.toast('Verification in progress', 'ok'); refresh(); } catch (e) { UI.toast(e.message, 'err'); } });
    wire('#rv-resolve', async () => {
      const summary = await UI.ask({ title: 'Resolve review', label: 'Verification result for the user', confirm: 'Resolve' });
      if (summary === null) return;
      try { await AegisAPI.setReviewStatus(d.id, 'resolved', summary); UI.toast('Review resolved', 'ok'); refresh(); }
      catch (e) { UI.toast(e.message, 'err'); }
    });
    wire('#rv-reopen', async () => {
      const note = await UI.ask({ title: 'Reopen review', label: 'Why is the fix not accepted?', confirm: 'Reopen' });
      if (note === null) return;
      try { await AegisAPI.setReviewStatus(d.id, 'reopened', note); UI.toast('Review reopened', 'ok'); refresh(); }
      catch (e) { UI.toast(e.message, 'err'); }
    });
    wire('#rv-info', async () => { try { await AegisAPI.requestReviewInfo(d.id); UI.toast('Marked — additional information required', 'ok'); refresh(); } catch (e) { UI.toast(e.message, 'err'); } });
    wire('#rv-complete', async () => {
      const summary = await UI.ask({ title: 'Complete review', label: 'Overall summary for the user',
        placeholder: 'What did you verify, what did you conclude?', confirm: 'Complete' });
      if (summary === null) return;
      try { await AegisAPI.completeReview(d.id, summary); UI.toast('Review completed', 'ok'); refresh(); }
      catch (e) { UI.toast(e.message, 'err'); }
    });
    wire('#rv-cancel', async () => {
      const ok = await UI.ask({ title: 'Cancel this review request?', label: 'Type "cancel" to confirm', confirm: 'Cancel request' });
      if (ok === null) return;
      try { await AegisAPI.cancelReview(d.id); UI.toast('Review cancelled', 'ok'); go('reviews'); }
      catch (e) { UI.toast(e.message, 'err'); }
    });

    const devSel = host.querySelector('#rv-dev');
    const assignBtn = host.querySelector('#rv-assign');
    if (devSel && assignBtn) {
      AegisAPI.reviewDevelopers(d.id).then(rows => {
        devSel.innerHTML = '<option value="">Select developer…</option>' +
          rows.map(x => `<option value="${UI.esc(x.id)}">${UI.esc(x.name)} — ${UI.esc(x.email)}</option>`).join('');
      }).catch(() => {});
      devSel.addEventListener('change', () => { assignBtn.disabled = !devSel.value; });
      assignBtn.addEventListener('click', async () => {
        if (!devSel.value) return;
        try { await AegisAPI.assignReview(d.id, devSel.value); UI.toast('Developer assigned', 'ok'); refresh(); }
        catch (e) { UI.toast(e.message, 'err'); }
      });
    }

    wire('#rv-send', async () => {
      const body = (host.querySelector('#rv-msg')?.value || '').trim();
      if (!body) { UI.toast('Write a message first', 'err'); return; }
      const isInternal = host.querySelector('#rv-internal')?.checked || false;
      try { await AegisAPI.reviewMessage(d.id, body, isInternal); UI.toast('Message sent', 'ok'); refresh(); }
      catch (e) { UI.toast(e.message, 'err'); }
    });
  }

  /* Human review panel on a scan result: request real developer verification,
     or follow the review that already exists for this scan. */
  async function initReviewPanel(host, scan) {
    const body = host.querySelector('#review-body');
    const stateEl = host.querySelector('#review-state');
    if (!body || !stateEl) return;
    let existing = null;
    try {
      const mine = await AegisAPI.reviews();
      existing = (mine || []).find(r => r.scan_id === scan.id)
        || null;
    } catch (_) { /* signed-out demo scans have no review list */ }
    const open = existing && existing.is_open;
    stateEl.textContent = open
      ? `review ${existing.status_label.toLowerCase()}`
      : existing ? 'a completed review exists for this scan'
      : 'no review requested yet';

    if (existing) {
      body.innerHTML = `
        <div class="prose">${existing.question ? UI.rich(existing.question) : '<span class="hint">No question was recorded for this review.</span>'}</div>
        <div class="row mt-8" style="gap:10px;align-items:center">
          <span class="badge" style="--sc:${REVIEW_TONE[existing.status] || 'var(--text-mute)'}">${UI.esc(existing.status_label)}</span>
          ${existing.developer_name ? `<span class="hint">Developer: ${UI.esc(existing.developer_name)}</span>` : ''}
          ${existing.progress ? `<span class="hint">${existing.progress.reviewed}/${existing.progress.findings_total} findings judged</span>` : ''}
        </div>
        <div class="row mt-8"><button class="btn btn-sm" id="open-review">Open review thread</button></div>`;
      body.querySelector('#open-review').addEventListener('click', () => openReview(existing.id));
      return;
    }

    body.innerHTML = `
      <div class="prose">Automated rules and AI suggestions can be wrong. A real developer on the
        AegisReview team will examine the evidence, confirm what is genuine, mark false
        positives, and explain the fix in plain language. Verdicts are recorded under the
        developer's name — nothing is auto-labelled as verified.</div>
      <div class="row mt-8 wrap" style="gap:10px;align-items:center">
        <button class="btn btn-primary btn-sm" id="ask-review">${UI.icon('shield', 13)} Request human review</button>
        <span class="hint" id="review-hint">free while in beta</span>
      </div>`;
    body.querySelector('#ask-review').addEventListener('click', async () => {
      const question = await UI.ask({
        title: 'Request human review',
        label: 'What would you like the developer to check?',
        placeholder: 'e.g. Is the command injection in run.py real? I tried exploiting it locally and failed.',
        confirm: 'Send request',
      });
      if (question === null) return;
      try {
        const review = await AegisAPI.requestReview(scan.id, question);
        UI.toast('Review requested — a developer will be assigned', 'ok');
        openReview(review.id);
      } catch (e) { UI.toast(e.message, 'err'); }
    });
  }

  function findingRow(f) {
    const trace = f.evidence && f.evidence.length > 1 ? `
      <div class="trace">
        <span class="tag src">source</span>
        <code class="mono" style="font-size:11.5px">${UI.esc(f.evidence[0].code)}</code>
        <span>→</span>
        <span class="tag sink">sink</span>
        <span class="mono" style="font-size:11.5px">line ${f.line}</span>
      </div>` : '';

    const lines = [f.line];
    if (f.evidence && f.evidence.length > 1) lines.unshift(f.evidence[0].line);
    const codeCtx = (f.evidence && f.evidence.length > 1)
      ? `<div class="code-block">
           <div class="code-line src"><span class="ln">${f.evidence[0].line}</span><span class="lc">${UI.esc(f.evidence[0].code)}</span></div>
           <div class="code-line hit"><span class="ln">${f.line}</span><span class="lc">${UI.esc(f.code)}</span></div>
         </div>`
      : `<div class="code-block"><div class="code-line hit"><span class="ln">${f.line}</span><span class="lc">${UI.esc(f.code)}</span></div></div>`;

    return `<div class="finding sev-${f.severity}" data-finding="${f.id}">
      <div class="finding-head">
        <span class="chev">${UI.icon('chev', 14)}</span>
        <div class="fh-main">
          <div class="fh-title">${UI.esc(f.title)} ${UI.sevBadge(f.severity)}</div>
          <div class="fh-meta">
            <span class="fh-loc">${UI.esc(f.file)}:${f.line}</span>
            <span class="mono">${UI.esc(f.rule_id)}</span>
            <span>${UI.esc(f.cwe)}</span>
            ${f.source_label === 'Dependency analysis' ? '<span class="badge" style="--sc:var(--text-mute)">Dependency analysis</span>' : '<span class="hint">Static scanner</span>'}
            <span class="hint">${UI.esc(({ high: 'Confirmed · high confidence', medium: 'Likely · medium confidence', low: 'Heuristic · low confidence' }[f.confidence]) || (f.confidence + ' confidence'))}</span>
            ${f.verification_state && f.verification_state !== 'automated'
              ? `<span class="badge" style="--sc:${f.verification_state === 'human_verified' ? 'var(--good)' : 'var(--text-mute)'}">${UI.esc(f.verification_label)}</span>` : ''}
            ${f.status !== 'open' ? `<span class="badge" style="--sc:var(--good)">${UI.esc(f.status)}</span>` : ''}
          </div>
        </div>
      </div>
      <div class="finding-body">
        ${codeCtx}
        ${trace}
        <div class="section-label">Why it matters</div>
        <div class="prose">${UI.rich(f.why)}</div>
        <div class="section-label">How to fix it</div>
        <div class="prose">${UI.rich(f.fix_hint)}</div>
        <div class="diff">
          <div class="diff-col diff-bad"><div class="diff-head">Vulnerable</div><pre>${UI.esc(f.vuln_example)}</pre></div>
          <div class="diff-col diff-good"><div class="diff-head">Fixed</div><pre>${UI.esc(f.fix_example)}</pre></div>
        </div>
        <div class="kv">
          <span><b>OWASP</b> ${UI.esc(f.owasp)}</span>
          <span><b>CWE</b> <a href="https://cwe.mitre.org/data/definitions/${UI.esc((f.cwe || '').replace(/\D/g, ''))}.html" target="_blank" rel="noopener">${UI.esc(f.cwe)}</a></span>
          <span><b>Verification</b> ${UI.esc(f.status)}</span>
          <span><b>Language</b> ${UI.esc(f.language)}</span>
          <span><b>Fingerprint</b> <code class="mono">${UI.esc(f.fingerprint)}</code></span>
        </div>
        <div class="triage">
          <button class="btn btn-sm" data-triage="fixed" data-id="${f.id}">${UI.icon('check', 13)} Mark fixed</button>
          <button class="btn btn-sm" data-triage="false-positive" data-id="${f.id}">False positive</button>
          <button class="btn btn-sm" data-triage="ignored" data-id="${f.id}">Ignore</button>
          <input placeholder="Add a note…" data-note="${f.id}" value="${UI.esc(f.note || '')}">
        </div>
      </div>
    </div>`;
  }

  function renderScanDetail(host, scan) {
    const repoMeta = scan.meta && scan.meta.repo;
    $('#page-sub').textContent = repoMeta
      ? `${repoMeta.url} · ${scan.files_scanned} files · ${scan.lines_scanned} lines · ${repoMeta.size_mb} MB`
      : `${scan.target} · ${scan.files_scanned} files · ${scan.lines_scanned} lines`;

    const c = { critical: scan.n_critical, high: scan.n_high, medium: scan.n_medium, low: scan.n_low, info: scan.n_info };
    const breakdown = scan.rule_breakdown || [];

    host.innerHTML = `<div class="view">
      <div class="row between wrap" style="margin-bottom:16px">
        <button class="btn btn-sm btn-ghost" id="back">${UI.icon('chev', 13)} Back</button>
        <div class="row" style="gap:7px">
          <button class="btn btn-sm" data-export="html">${UI.icon('download', 13)} HTML</button>
          <button class="btn btn-sm" data-export="markdown">${UI.icon('download', 13)} Markdown</button>
          <button class="btn btn-sm" data-export="sarif">${UI.icon('download', 13)} SARIF</button>
          <button class="btn btn-sm" data-export="json">${UI.icon('download', 13)} JSON</button>
          <button class="btn btn-sm" data-export="pdf">${UI.icon('download', 13)} PDF</button>
        </div>
      </div>

      <div class="grid g-hero">
        <div class="panel">
          <div class="panel-head"><h3>${UI.icon('shield', 15)} Result</h3>
            <span class="sub">${UI.timeAgo(scan.created_at)}</span></div>
          <div class="panel-body" style="display:grid;place-items:center;gap:12px">
            ${UI.scoreRing(scan.score, scan.grade, 150)}
            <div style="text-align:center">
              <div style="font-weight:650;color:${verdictColor(scan.verdict)}">${UI.esc(scan.verdict)}</div>
              <div class="hint mt-8">${scan.files_scanned} files · ${scan.lines_scanned} lines · ${scan.duration_ms} ms · ${new Set((scan.findings || []).map(f => f.file)).size} files with findings</div>
            </div>
          </div>
        </div>

        <div class="grid" style="gap:16px;align-content:start">
          <div class="grid g-4">
            ${statTile('Critical', c.critical, 'immediate risk', 'alert', c.critical ? 'var(--critical)' : null)}
            ${statTile('High', c.high, 'fix before merge', 'alert', c.high ? 'var(--high)' : null)}
            ${statTile('Medium', c.medium, 'needs attention', 'chart', c.medium ? 'var(--medium)' : null)}
            ${statTile('Low', c.low, 'cleanup', 'chart', c.low ? 'var(--low)' : null)}
          </div>
          <div class="panel">
            <div class="panel-head"><h3>Rule breakdown</h3><span class="sub">${breakdown.length} distinct</span></div>
            <div class="panel-body tight">
              ${breakdown.length ? breakdown.slice(0, 5).map(r => `
                <div class="list-row" style="padding:8px 4px;cursor:default">
                  <i class="sev-dot sev-${r.severity}"></i>
                  <div class="lr-main">
                    <div class="lr-title" style="font-size:12.5px">${UI.esc(r.title)}</div>
                    <div class="lr-meta mono" style="font-size:10.5px">${UI.esc(r.rule_id)} · ${UI.esc(r.cwe)}</div>
                  </div>
                  <span class="bar-count">×${r.count}</span>
                </div>`).join('') : UI.empty('No findings', 'This code passed every rule')}
            </div>
          </div>
        </div>
      </div>

      <div class="panel mt-16">
        <div class="panel-head"><h3>Findings</h3>
          <span class="sub">${scan.findings.length} total</span></div>
        <div class="filters">
          <div class="row wrap" style="gap:6px" id="sev-filters">
            <button class="chip on" data-sev="all">All <span class="n">${scan.findings.length}</span></button>
            ${UI.SEV.filter(s => c[s]).map(s =>
              `<button class="chip" data-sev="${s}">${s} <span class="n">${c[s]}</span></button>`).join('')}
          </div>
          <div class="search">
            ${UI.icon('search', 14)}
            <input placeholder="Filter by title, file or rule…" id="f-search">
          </div>
        </div>
        <div class="panel-body flush" id="finding-list">
          ${scan.findings.length ? scan.findings.map(findingRow).join('') : UI.empty('Clean bill of health', 'No rule matched this code')}
        </div>
      </div>

      <div class="panel mt-16" id="review-panel">
        <div class="panel-head"><h3>${UI.icon('shield', 15)} Human developer review</h3>
          <span class="sub" id="review-state">checking…</span></div>
        <div class="panel-body">
          <div id="review-body">${UI.skeletonRows(2)}</div>
        </div>
      </div>

      <div class="panel mt-16" id="ai-panel">
        <div class="panel-head"><h3>${UI.icon('bolt', 15)} AI recommendations</h3>
          <span class="sub" id="ai-config">checking configuration…</span></div>
        <div class="panel-body">
          <div id="ai-list">${UI.skeletonRows(2)}</div>
          <div class="sep"></div>
          <div class="row wrap" style="gap:10px;align-items:center">
            <label class="hint" style="display:flex;gap:7px;align-items:center;cursor:pointer">
              <input type="checkbox" id="ai-consent">
              I consent to sending this scan's findings and code snippets to the configured AI provider
            </label>
            <button class="btn btn-primary btn-sm" id="ai-run" disabled>${UI.icon('bolt', 13)} Run AI review</button>
          </div>
          <div class="hint mt-8" id="ai-note"></div>
        </div>
      </div>
    </div>`;

    $('#back').addEventListener('click', () => go(state.lastList || homeView(roleOf())));
    host.querySelectorAll('[data-export]').forEach(btn => btn.addEventListener('click', async () => {
      try { await AegisAPI.downloadExport(scan.id, btn.dataset.export); UI.toast('Report downloaded', 'ok'); }
      catch (e) { UI.toast(e.message, 'err'); }
    }));

    host.querySelectorAll('.finding-head').forEach(head => head.addEventListener('click', () => {
      head.parentElement.classList.toggle('open');
    }));

    host.querySelectorAll('[data-triage]').forEach(btn => btn.addEventListener('click', async (e) => {
      e.stopPropagation();
      const note = host.querySelector(`[data-note="${btn.dataset.id}"]`)?.value || null;
      try {
        await AegisAPI.triage(btn.dataset.id, btn.dataset.triage, note);
        UI.toast(`Marked ${btn.dataset.triage}`, 'ok');
        openScan(scan.id);
      } catch (err) { UI.toast(err.message, 'err'); }
    }));

    const list = host.querySelector('#finding-list');
    const applyFilters = () => {
      const q = (host.querySelector('#f-search').value || '').toLowerCase();
      const sev = host.querySelector('#sev-filters .chip.on')?.dataset.sev || 'all';
      scan.findings.forEach(f => {
        const el = list.querySelector(`[data-finding="${f.id}"]`);
        if (!el) return;
        const hay = `${f.title} ${f.file} ${f.rule_id} ${f.cwe}`.toLowerCase();
        const show = (sev === 'all' || f.severity === sev) && (!q || hay.includes(q));
        el.style.display = show ? '' : 'none';
      });
    };
    host.querySelector('#f-search').addEventListener('input', applyFilters);
    host.querySelectorAll('#sev-filters .chip').forEach(chip => chip.addEventListener('click', () => {
      host.querySelectorAll('#sev-filters .chip').forEach(c => c.classList.toggle('on', c === chip));
      applyFilters();
    }));

    initAiPanel(host, scan);
    initReviewPanel(host, scan);
  }

  /* ------------------------------------------------------------------ *
   * AI recommendations panel (PDF M10 — consent-gated, config-aware)
   * ------------------------------------------------------------------ */
  /* AI output is a SUGGESTION. It is never rendered as a confirmed finding —
     verified scanner findings live in the separate Findings panel above. */
  function aiRecRow(r) {
    return `<div class="list-row" style="cursor:default;align-items:flex-start">
      <i class="sev-dot sev-${UI.esc(r.severity)}" style="flex:none;margin-top:5px"></i>
      <div class="lr-main">
        <div class="lr-title">${UI.esc(r.title)}
          ${UI.sevBadge(r.severity)}
          <span class="badge" style="--sc:var(--accent)">AI suggestion</span>
          <span class="badge" style="--sc:var(--text-mute)">unverified</span></div>
        <div class="lr-meta">${UI.esc(r.message)}</div>
        ${r.file ? `<div class="lr-meta mono">${UI.esc(r.file)}${r.line ? ':' + r.line : ''}</div>` : ''}
        ${r.fix_example ? `<pre class="code mono" style="margin-top:8px;white-space:pre-wrap">${UI.esc(r.fix_example)}</pre>` : ''}
        ${r.model ? `<div class="lr-meta">Suggested by ${UI.esc(r.provider || 'your provider')} · <span class="mono">${UI.esc(r.model)}</span></div>` : ''}
      </div>
      <span class="hint">${UI.timeAgo(r.created_at)}</span>
    </div>`;
  }

  async function initAiPanel(host, scan) {
    const list = host.querySelector('#ai-list');
    const cfg = host.querySelector('#ai-config');
    const runBtn = host.querySelector('#ai-run');
    const consent = host.querySelector('#ai-consent');
    const note = host.querySelector('#ai-note');

    const [status, existing] = await Promise.all([
      AegisAPI.aiStatus().catch(() => ({ enabled: false })),
      AegisAPI.recommendations(scan.id).catch(() => []),
    ]);

    const paint = (recs) => {
      list.innerHTML = recs.length
        ? `<div class="panel-body flush" style="margin:-8px -16px">${recs.map(aiRecRow).join('')}</div>`
        : `<div class="hint" style="padding:4px 0">No AI recommendations yet for this scan.</div>`;
    };
    paint(existing);

    // BYOK: the review runs on the user's OWN key. There is no platform key,
    // so without their own configuration the button stays disabled.
    if (!status.enabled) {
      cfg.innerHTML = '<span style="color:var(--text-mute)">your own API key required</span>';
      runBtn.disabled = true;
      // Plain sentences explaining each state — status CODES, not credentials.
      const why = {
        no_api_key: 'You have not added an API key yet.', // aegis:ignore AEGIS-AUTH-002
        configuration_disabled: 'Your AI provider configuration is saved but turned off.',
        invalid_api_key: 'Your provider rejected your saved API key.', // aegis:ignore AEGIS-AUTH-002
        insufficient_permissions: 'Your provider account rejected the request — check its permissions and billing.',
        model_not_available: 'Your configured model is not available on your provider account.',
        provider_unavailable: 'Your provider could not be reached on the last test.',
        configuration_error: 'Your configuration is not valid yet.',
      }[status.reason] || 'Your AI provider is not ready yet.';
      note.innerHTML = `${UI.esc(why)} AI-assisted review uses <strong>your own</strong> AI provider key —
        AegisReview never calls a model with a platform-owned key. Set it up under
        <a href="/settings/ai-provider" id="ai-goto-config">AI Provider Configuration</a>.
        The rule-based findings above are complete and unaffected.`;
      note.querySelector('#ai-goto-config')?.addEventListener('click', (e) => {
        e.preventDefault(); go('aiprovider');
      });
      return;
    }
    cfg.textContent = `your key · ${status.provider_label || status.provider || 'provider'} · ${status.model || 'model unknown'}`;
    note.innerHTML = `Your code and the findings above are sent to <strong>your own</strong> provider account only
      when you tick consent and press Run — your provider may charge you for that usage.
      AI output is labelled <em>AI suggestion / unverified</em> and is never added to the verified findings above.
      <a href="/settings/ai-provider" id="ai-goto-config">Manage AI Provider Configuration</a>`;
    note.querySelector('#ai-goto-config')?.addEventListener('click', (e) => {
      e.preventDefault(); go('aiprovider');
    });

    const sync = () => { runBtn.disabled = !consent.checked; };
    consent.addEventListener('change', sync);
    sync();

    runBtn.addEventListener('click', async () => {
      if (!consent.checked) return UI.toast('Consent is required before sending data', 'err');
      runBtn.disabled = true;
      runBtn.innerHTML = `<span class="spinner"></span> Reviewing…`;
      try {
        const recs = await AegisAPI.aiReview(scan.id, true);
        paint(recs);
        UI.toast(`${recs.length} AI suggestions received — unverified, review before acting`, 'ok');
      } catch (e) {
        UI.toast(e.message, 'err');
        // the rule-based results on this page are untouched by an AI failure
        note.innerHTML = `<span style="color:var(--critical)">${UI.esc(e.message)}</span>
          <div class="hint mt-8">The rule-based findings above are unaffected.</div>`;
      } finally {
        runBtn.innerHTML = `${UI.icon('bolt', 13)} Run AI review`;
        sync();
      }
    });
  }

  /* ------------------------------------------------------------------ *
   * AI Provider Configuration — bring your own key (BYOK)
   *
   * The API key typed here is sent once, over HTTPS, to our backend, which
   * encrypts it and never returns it. It is never written to localStorage,
   * never rendered back, and only a masked form is ever displayed.
   * ------------------------------------------------------------------ */
  /* Connection-status vocabulary shared with the API. The *_api_key property
     names below are status CODES, not credentials — the rule engine's
     hardcoded-credential pattern matches them, so the false positive is
     explicitly suppressed. */
  const AI_STATUS_TONE = {
    connected: 'var(--good)',
    invalid_api_key: 'var(--critical)', // aegis:ignore AEGIS-AUTH-002
    insufficient_permissions: 'var(--high)',
    model_not_available: 'var(--medium)',
    provider_unavailable: 'var(--medium)',
    configuration_error: 'var(--high)',
  };
  /* User-facing troubleshooting copy keyed by the API's connection-status
     vocabulary. These are help SENTENCES, not credentials — the rule engine's
     hardcoded-credential pattern matches the *_api_key property names below,
     so that false positive is explicitly suppressed on each line. */
  const AI_HELP = {
    invalid_api_key: 'Your provider rejected this key. Generate a new key in your provider console and save it here.', // aegis:ignore AEGIS-AUTH-002
    insufficient_permissions: 'The key works but lacks access. Check your provider account permissions, billing and credit balance.',
    model_not_available: 'The key authenticated, but this model is not enabled for your provider account. Pick a different model.',
    provider_unavailable: 'The provider could not be reached. This is usually a provider outage or a network restriction — try again shortly.',
    configuration_error: 'The configuration is not valid. Check the provider, model and (for a custom endpoint) the base URL.',
  };

  async function renderAiProvider(host) {
    const me = AegisAPI.user() || {};
    let data;
    try { data = await AegisAPI.aiConfig(); }
    catch (e) { host.innerHTML = `<div class="view">${UI.empty('Could not load configuration', UI.esc(e.message))}</div>`; return; }

    const cfg = data.config;
    const providers = data.providers || [];
    const encOk = data.encryption_available;
    const selected = state.aiProviderPick || cfg.provider || providers[0]?.id || 'openai';
    const spec = providers.find(p => p.id === selected) || providers[0];
    const tone = AI_STATUS_TONE[cfg.status] || 'var(--text-mute)';

    host.innerHTML = `<div class="view">
      <div class="panel">
        <div class="panel-head">
          <h3>${UI.icon('bolt', 15)} AI Provider Configuration</h3>
          <span class="sub">${cfg.configured ? 'configured' : 'not configured'}</span>
        </div>
        <div class="panel-body">
          <div style="border:1px solid var(--border);border-radius:var(--radius);padding:12px 14px;margin-bottom:16px;background:var(--panel-2)">
            <strong>Bring your own API key.</strong> Connect your preferred supported AI provider to
            enable AI-assisted security reviews. Your provider may charge you separately for API usage —
            AegisReview does not sell AI access and never calls a model with a platform-owned key.
          </div>

          ${!encOk ? `<div class="err-msg" style="margin-bottom:16px">${UI.esc(data.encryption_message ||
            'Secure key storage is unavailable on this server, so API keys cannot be saved.')}</div>` : ''}

          ${cfg.configured ? `
          <div class="grid g-3" style="margin-bottom:16px">
            ${statTile('Provider', UI.esc(cfg.provider_label), '', 'plug')}
            ${statTile('Model', `<span style="font-size:17px">${UI.esc(cfg.model || '—')}</span>`, '', 'code')}
            ${statTile('Connection status', `<span style="font-size:17px;color:${tone}">${UI.esc(cfg.status_label)}</span>`, '', 'shield')}
          </div>
          <div class="row wrap" style="gap:10px;align-items:center;margin-bottom:14px">
            <span class="hint">Saved key: <span class="mono">${UI.esc(cfg.key_mask || '••••')}</span>
              · last 4 <span class="mono">${UI.esc(cfg.key_tail || '—')}</span></span>
            <span class="hint">Last successful connection: ${cfg.last_success_at ? UI.esc(new Date(cfg.last_success_at).toLocaleString()) : 'never'}</span>
            <span class="hint">Last tested: ${cfg.last_tested_at ? UI.esc(new Date(cfg.last_tested_at).toLocaleString()) : 'never'}</span>
          </div>
          ${cfg.status && cfg.status !== 'connected' ? `<div class="err-msg" style="margin-bottom:14px">${UI.esc(AI_HELP[cfg.status] || 'The last connection test did not succeed.')}</div>` : ''}
          ` : `<div class="hint" style="margin-bottom:14px">No AI provider configured yet. Rule-based scanning already works — add your own key below to turn on AI-assisted reviews.</div>`}

          <form id="ai-form" autocomplete="off">
            <div class="field">
              <label for="ai-provider">Select provider</label>
              <select id="ai-provider">
                ${providers.map(p => `<option value="${UI.esc(p.id)}"${p.id === selected ? ' selected' : ''}>${UI.esc(p.label)}</option>`).join('')}
              </select>
              <div class="hint mt-8" id="ai-provider-help">${UI.esc(spec?.help_text || '')}</div>
            </div>

            <div class="field ${spec?.supports_custom_base ? '' : 'hide'}" id="ai-custom-wrap">
              <label for="ai-custom-base">Custom endpoint base URL</label>
              <input id="ai-custom-base" type="url" placeholder="https://api.example.com/v1"
                     value="${UI.esc(cfg.custom_base_url || '')}" autocomplete="off">
              <div class="hint mt-8">Must be public HTTPS. Private, loopback and link-local addresses are rejected.</div>
            </div>

            <div class="field">
              <label for="ai-key">API key ${cfg.configured ? '(leave blank to keep the saved key)' : ''}</label>
              <div class="pw-wrap">
                <input id="ai-key" type="password" autocomplete="off" spellcheck="false"
                       placeholder="${UI.esc(spec?.key_hint || 'Your provider API key')}">
                <button type="button" class="pw-toggle" id="ai-key-toggle" aria-label="Show API key">Show</button>
              </div>
              <div class="hint mt-8">
                Stored encrypted on the server and never returned to the browser.
                ${spec?.docs_url ? `<a href="${UI.esc(spec.docs_url)}" target="_blank" rel="noopener noreferrer">Where do I get a key?</a>` : ''}
              </div>
            </div>

            <div class="field">
              <label for="ai-model">Model</label>
              <input id="ai-model" list="ai-model-list" autocomplete="off"
                     value="${UI.esc(state.aiModelPick || (cfg.provider === selected ? cfg.model : '') || spec?.models?.[0] || '')}"
                     placeholder="Model name, e.g. ${UI.esc(spec?.models?.[0] || 'model-id')}">
              <datalist id="ai-model-list">
                ${(spec?.models || []).map(m => `<option value="${UI.esc(m)}"></option>`).join('')}
              </datalist>
              <div class="hint mt-8">You can also type any model id your provider account can use.</div>
            </div>

            <div class="field">
              <label style="display:flex;gap:8px;align-items:center;cursor:pointer">
                <input type="checkbox" id="ai-enabled" ${cfg.configured ? (cfg.is_enabled ? 'checked' : '') : 'checked'}>
                Enable AI-assisted reviews with this configuration
              </label>
            </div>

            <div class="row wrap" style="gap:10px;align-items:center">
              <button type="button" class="btn btn-ghost btn-sm" id="ai-test">${UI.icon('plug', 13)} Test connection</button>
              <button type="submit" class="btn btn-primary btn-sm" id="ai-save">${cfg.configured ? 'Save configuration' : 'Save configuration'}</button>
              ${cfg.configured ? '<button type="button" class="btn btn-ghost btn-sm" id="ai-remove">Remove API key</button>' : ''}
            </div>
            <div class="hint mt-8" id="ai-test-result" role="status"></div>
          </form>
        </div>
      </div>

      <div class="panel mt-16">
        <div class="panel-head"><h3>${UI.icon('shield', 15)} How your key is protected</h3></div>
        <div class="panel-body">
          <ul class="hint" style="margin:0;padding-left:18px;line-height:1.7">
            <li>Your key is encrypted (Fernet / AES + HMAC) before it is stored. Plaintext is never written to the database.</li>
            <li>It is never returned to the browser, never written to logs, and never included in reports.</li>
            <li>AI requests are made with <strong>your</strong> key — usage and billing stay on your provider account.</li>
            <li>Support staff and Developers can see a sanitized status (provider, model, error category) to help you — <strong>never your key</strong>.</li>
            <li>AI output is labelled as a suggestion and is never reported as a confirmed vulnerability. The rule-based scanner stays independent.</li>
          </ul>
        </div>
      </div>

      <div class="panel mt-16">
        <div class="panel-head"><h3>${UI.icon('book', 15)} Setup help &amp; troubleshooting</h3></div>
        <div class="panel-body">
          <ol class="hint" style="margin:0 0 12px;padding-left:18px;line-height:1.8">
            <li>Create an API key in your provider's own console and make sure the account has credit or billing enabled.</li>
            <li>Select that provider above, paste the key and choose a model your account can use.</li>
            <li>Press <strong>Test connection</strong>. The status only shows <em>Connected</em> after a real request to your provider succeeds.</li>
            <li>Press <strong>Save configuration</strong>, then open any scan and run an AI-assisted review.</li>
          </ol>
          <div class="hint">Common problems: <strong>Invalid API Key</strong> (key wrong or revoked),
            <strong>Insufficient Permissions</strong> (no credit / restricted key),
            <strong>Model Not Available</strong> (that model is not enabled on your account),
            <strong>Provider Unavailable</strong> (provider outage or network block),
            <strong>Configuration Error</strong> (bad model name or custom endpoint).</div>
          <div class="row wrap mt-16" style="gap:10px;align-items:center">
            <button type="button" class="btn btn-ghost btn-sm" id="ai-ask-help">${UI.icon('ticket', 13)} Request configuration help</button>
            <span class="hint">Support and Developers can see your provider, model and error category to help you — never your API key.</span>
          </div>
        </div>
      </div>

      <div class="panel mt-16" id="ai-history-panel">
        <div class="panel-head"><h3>${UI.icon('list', 15)} Connection history</h3>
          <span class="sub">sanitized — no key material</span></div>
        <div class="panel-body flush" id="ai-history">${UI.skeletonRows(3)}</div>
      </div>
    </div>`;

    // ---- provider switch: update hints, model list, custom URL visibility ----
    const providerSel = host.querySelector('#ai-provider');
    providerSel.addEventListener('change', () => {
      state.aiProviderPick = providerSel.value;
      state.aiModelPick = null;
      renderAiProvider(host);
    });

    const keyInput = host.querySelector('#ai-key');
    host.querySelector('#ai-key-toggle').addEventListener('click', function () {
      const showing = keyInput.type === 'password';
      keyInput.type = showing ? 'text' : 'password';
      this.textContent = showing ? 'Hide' : 'Show';
    });

    const modelInput = host.querySelector('#ai-model');
    const result = host.querySelector('#ai-test-result');
    const readForm = () => ({
      provider: providerSel.value,
      model: modelInput.value.trim(),
      api_key: keyInput.value.trim() || null,
      custom_base_url: host.querySelector('#ai-custom-base')?.value.trim() || null,
      is_enabled: host.querySelector('#ai-enabled').checked,
    });

    const paintResult = (body) => {
      const tone = AI_STATUS_TONE[body.status] || 'var(--text-mute)';
      result.innerHTML = `<span style="color:${tone};font-weight:600">${UI.esc(body.label || body.status)}</span>
        — ${UI.esc(body.message || '')}
        ${body.latency_ms != null ? ` <span class="hint">(${body.latency_ms} ms)</span>` : ''}
        ${AI_HELP[body.status] && body.status !== 'connected' ? `<div class="hint mt-8">${UI.esc(AI_HELP[body.status])}</div>` : ''}`;
    };

    host.querySelector('#ai-test').addEventListener('click', async () => {
      result.textContent = 'Testing the connection with your provider…';
      try {
        const body = await AegisAPI.testAiConfig(readForm());
        paintResult(body);
        loadAiHistory(host);
      } catch (e) {
        result.innerHTML = `<span style="color:var(--critical)">${UI.esc(e.message)}</span>`;
      }
    });

    host.querySelector('#ai-form').addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const payload = readForm();
      if (!cfg.configured && !payload.api_key) {
        result.innerHTML = '<span style="color:var(--critical)">Enter your API key to save a new configuration.</span>';
        return;
      }
      try {
        const saved = await AegisAPI.saveAiConfig(payload);
        // never keep the typed secret in the DOM after saving
        keyInput.value = '';
        UI.toast('AI provider configuration saved', 'ok');
        state.aiModelPick = saved.config.model;
        renderAiProvider(host);
      } catch (e) {
        result.innerHTML = `<span style="color:var(--critical)">${UI.esc(e.message)}</span>`;
      }
    });

    host.querySelector('#ai-ask-help')?.addEventListener('click', async () => {
      const problem = window.prompt('Describe the problem you are having with your AI provider setup.\n\nDo NOT paste your API key — it is never needed and will be redacted.');
      if (!problem || !problem.trim()) return;
      try {
        await AegisAPI.createCategorizedTicket({
          subject: 'AI provider configuration help',
          message: problem.trim(),
          category: 'api_configuration',
          provider: cfg.provider || providerSel.value,
          error_category: cfg.status && cfg.status !== 'connected' ? cfg.status : null,
        });
        UI.toast('Support request created — we can see sanitized diagnostics only', 'ok');
      } catch (e) { UI.toast(e.message, 'err'); }
    });

    host.querySelector('#ai-remove')?.addEventListener('click', async () => {
      const ok = window.confirm('Remove your saved API key? AI-assisted reviews will stop until you add a new one. Rule-based scanning is unaffected.');
      if (!ok) return;
      try {
        await AegisAPI.deleteAiConfig();
        UI.toast('API key removed', 'ok');
        state.aiProviderPick = null; state.aiModelPick = null;
        renderAiProvider(host);
      } catch (e) { UI.toast(e.message, 'err'); }
    });

    loadAiHistory(host);
  }

  async function loadAiHistory(host) {
    const el = host.querySelector('#ai-history');
    if (!el) return;
    try {
      const { history } = await AegisAPI.aiDiagnostics(20);
      el.innerHTML = history.length ? history.map(h => `
        <div class="list-row" style="cursor:default;align-items:flex-start">
          <span class="badge" style="flex:none;--sc:${AI_STATUS_TONE[h.status] || 'var(--text-mute)'}">${UI.esc(h.status_label)}</span>
          <div class="lr-main">
            <div class="lr-title">${UI.esc(h.provider_label)} · <span class="mono">${UI.esc(h.model || '—')}</span></div>
            <div class="lr-meta">${h.http_status ? 'HTTP ' + h.http_status + ' · ' : ''}${h.latency_ms != null ? h.latency_ms + ' ms · ' : ''}${UI.esc(h.trigger)} · ${UI.timeAgo(h.created_at)}</div>
          </div>
        </div>`).join('') : UI.empty('No connection tests yet', 'Press "Test connection" to verify your configuration');
    } catch (e) {
      el.innerHTML = UI.empty('Could not load history', UI.esc(e.message));
    }
  }

  /* ------------------------------------------------------------------ *
   * AI configuration support — Developer and Support dashboards
   *
   * Staff see SANITIZED diagnostics only: provider, model, connection status
   * and error category. A user's API key is never sent to these screens —
   * there is no endpoint that could return one.
   * ------------------------------------------------------------------ */
  async function renderAiSupport(host) {
    const me = AegisAPI.user() || {};
    const isDeveloper = me.role === 'developer';
    if (!['developer', 'support', 'admin', 'super_admin'].includes(me.role)) {
      host.innerHTML = `<div class="view">${UI.empty('Support staff role required', 'Your role is ' + (me.role || 'unknown'))}</div>`;
      return;
    }

    let payload;
    try {
      payload = isDeveloper ? await AegisAPI.developerAiSupport()
                            : await AegisAPI.supportAiTickets();
    } catch (e) {
      host.innerHTML = `<div class="view">${UI.empty('Could not load requests', UI.esc(e.message))}</div>`;
      return;
    }

    const tickets = payload.tickets || [];
    const counts = payload.counts || {};
    const aiCats = payload.ai_categories || [];

    const statCards = isDeveloper ? [
      [counts.total ?? 0, 'Assigned requests'],
      [counts.open ?? 0, 'Open'],
      [counts.ai_configuration ?? 0, 'AI configuration'],
      [counts.closed ?? 0, 'Resolved'],
    ] : [
      [tickets.length, 'All tickets'],
      [tickets.filter(t => t.status !== 'closed').length, 'Active'],
      [tickets.filter(t => t.is_ai_issue).length, 'AI configuration'],
      [tickets.filter(t => t.status === 'closed').length, 'Resolved'],
    ];

    host.innerHTML = `<div class="view">
      <div class="grid g-4">
        ${statCards.map(([v, l]) => statTile(l, v, '', 'plug')).join('')}
      </div>

      <div class="panel mt-16"><div class="panel-body" style="background:var(--panel-2)">
        <strong>Sanitized diagnostics only.</strong> You can see a user's provider, model, connection
        status and error category to help them troubleshoot. A user's API key is never visible to
        Support, Developers or administrators — there is no endpoint that returns one.
      </div></div>

      <div class="panel mt-16">
        <div class="panel-head">
          <h3>${UI.icon('plug', 15)} ${isDeveloper ? 'Assigned configuration requests' : 'Configuration tickets'}</h3>
          <span class="sub">${tickets.length} total</span>
        </div>
        <div class="panel-body flush">
          ${tickets.length ? tickets.map(t => `
            <div class="list-row" data-ai-ticket="${UI.esc(t.id)}" style="align-items:flex-start;cursor:pointer">
              <span class="badge" style="flex:none;--sc:${t.status === 'closed' ? 'var(--text-mute)' : t.status === 'responded' ? 'var(--good)' : t.status === 'forwarded' ? 'var(--medium)' : 'var(--high)'}">${UI.esc(t.status)}</span>
              <div class="lr-main">
                <div class="lr-title">${UI.esc(t.subject)}
                  ${t.is_ai_issue ? '<span class="badge" style="--sc:var(--accent)">AI config</span>' : ''}</div>
                <div class="lr-meta">${UI.esc(t.creator_name || t.creator_email || '—')} ·
                  ${UI.esc(t.category_label || t.category)}${t.provider ? ' · ' + UI.esc(t.provider) : ''}
                  ${t.error_category ? ' · ' + UI.esc(t.error_category) : ''} · ${UI.timeAgo(t.created_at)}</div>
              </div>
              <span class="chev">${UI.icon('chev', 14)}</span>
            </div>`).join('') : UI.empty('Nothing here yet',
              isDeveloper ? 'Support escalates configuration issues to you here'
                          : 'Configuration tickets raised by users appear here')}
        </div>
      </div>
      <div id="ai-support-detail" class="mt-16"></div>

      ${!isDeveloper && aiCats.length ? `
      <div class="panel mt-16">
        <div class="panel-head"><h3>${UI.icon('list', 15)} Categories</h3></div>
        <div class="panel-body">
          <div class="row wrap" style="gap:8px">
            ${Object.entries(payload.categories || {}).map(([k, v]) =>
              `<span class="chip">${UI.esc(v)}${counts[k] ? ' · ' + counts[k] : ''}</span>`).join('')}
          </div>
        </div>
      </div>` : ''}
    </div>`;

    host.querySelectorAll('[data-ai-ticket]').forEach(row =>
      row.addEventListener('click', () => openAiSupportTicket(row.dataset.aiTicket, host, isDeveloper)));
  }

  async function openAiSupportTicket(ticketId, host, isDeveloper) {
    const box = host.querySelector('#ai-support-detail');
    box.innerHTML = `<div class="panel"><div class="panel-body">${UI.skeletonRows(3)}</div></div>`;
    let data;
    try {
      data = isDeveloper ? await AegisAPI.developerAiSupportDetail(ticketId)
                         : await AegisAPI.supportAiTicket(ticketId);
    } catch (e) {
      box.innerHTML = `<div class="panel"><div class="panel-body">${UI.empty('Could not open request', UI.esc(e.message))}</div></div>`;
      return;
    }
    const t = data.ticket;
    const cfg = data.requester_ai_config;
    const messages = data.messages || [];
    const advice = data.troubleshooting || [];

    box.innerHTML = `<div class="panel">
      <div class="panel-head">
        <h3>${UI.icon('ticket', 15)} ${UI.esc(t.subject)}</h3>
        <span class="sub">${UI.esc(t.category_label || t.category)} · ${UI.esc(t.status)}</span>
      </div>
      <div class="panel-body">
        <div class="hint" style="margin-bottom:12px">${UI.esc(t.message)}</div>

        ${cfg ? `
        <div class="panel" style="background:var(--panel-2);margin-bottom:14px">
          <div class="panel-head"><h3>${UI.icon('bolt', 14)} User's AI configuration</h3>
            <span class="sub">sanitized</span></div>
          <div class="panel-body">
            <div class="row wrap" style="gap:16px">
              <span class="hint">Provider: <strong>${UI.esc(cfg.provider_label || 'not configured')}</strong></span>
              <span class="hint">Model: <span class="mono">${UI.esc(cfg.model || '—')}</span></span>
              <span class="hint">Status: <strong style="color:${AI_STATUS_TONE[cfg.status] || 'var(--text-mute)'}">${UI.esc(cfg.status_label)}</strong></span>
              <span class="hint">Error category: <span class="mono">${UI.esc(cfg.error_category || '—')}</span></span>
              <span class="hint">Last success: ${cfg.last_success_at ? UI.esc(new Date(cfg.last_success_at).toLocaleString()) : 'never'}</span>
            </div>
            ${(cfg.recent_tests || []).length ? `
              <div class="hint mt-8">Recent connection tests: ${cfg.recent_tests.slice(0, 5).map(r =>
                `${UI.esc(r.status_label)}${r.http_status ? ' (HTTP ' + r.http_status + ')' : ''}`).join(' · ')}</div>` : ''}
            <div class="hint mt-8" style="color:var(--text-mute)">API key: never visible to staff.</div>
          </div>
        </div>` : ''}

        ${advice.length ? `
        <div class="panel" style="background:var(--panel-2);margin-bottom:14px">
          <div class="panel-head"><h3>${UI.icon('book', 14)} Troubleshooting guidance</h3></div>
          <div class="panel-body">
            <ul class="hint" style="margin:0;padding-left:18px;line-height:1.7">
              ${advice.map(a => `<li>${UI.esc(a)}</li>`).join('')}
            </ul>
          </div>
        </div>` : ''}

        <div class="panel-head" style="padding:0"><h3>${UI.icon('list', 14)} Conversation</h3></div>
        <div class="panel-body flush">
          ${messages.length ? messages.map(m => `
            <div class="list-row" style="cursor:default;align-items:flex-start">
              <span class="badge" style="flex:none;--sc:${m.is_internal ? 'var(--medium)' : 'var(--accent)'}">${m.is_internal ? 'internal' : UI.esc(m.author_role)}</span>
              <div class="lr-main">
                <div class="lr-title">${UI.esc(m.author_name || m.author_role)}</div>
                <div class="lr-meta">${UI.esc(m.body)}</div>
              </div>
              <span class="hint">${UI.timeAgo(m.created_at)}</span>
            </div>`).join('') : UI.empty('No replies yet', 'Start the conversation below')}
        </div>

        <div class="sep"></div>
        <div class="field">
          <label for="ai-reply">${isDeveloper ? 'Reply with technical guidance' : 'Reply to the user'}</label>
          <textarea id="ai-reply" rows="3" placeholder="Explain what to change in their provider configuration…"></textarea>
        </div>
        <div class="row wrap" style="gap:10px;align-items:center">
          <label class="hint" style="display:flex;gap:6px;align-items:center;cursor:pointer">
            <input type="checkbox" id="ai-internal"> Internal note (hidden from the user)</label>
          <button class="btn btn-primary btn-sm" id="ai-send">Send reply</button>
          ${!isDeveloper ? '<button class="btn btn-ghost btn-sm" id="ai-assign">Assign to developer</button>' : ''}
          <button class="btn btn-ghost btn-sm" id="ai-resolve">Mark resolved</button>
        </div>
        <div class="hint mt-8" id="ai-support-msg" role="status"></div>
      </div>
    </div>`;

    const msg = box.querySelector('#ai-support-msg');
    box.querySelector('#ai-send').addEventListener('click', async () => {
      const body = box.querySelector('#ai-reply').value.trim();
      if (!body) { msg.textContent = 'Write a reply first.'; return; }
      try {
        if (isDeveloper) {
          // developers reply through the same support thread endpoint
          await AegisAPI.supportReplyTicket(ticketId, body, box.querySelector('#ai-internal').checked);
        } else {
          await AegisAPI.supportReplyTicket(ticketId, body, box.querySelector('#ai-internal').checked);
        }
        UI.toast('Reply sent', 'ok');
        openAiSupportTicket(ticketId, host, isDeveloper);
      } catch (e) { msg.textContent = e.message; }
    });

    box.querySelector('#ai-resolve').addEventListener('click', async () => {
      const notes = window.prompt('Resolution notes (required) — what fixed the configuration issue?');
      if (!notes || !notes.trim()) return;
      try {
        await AegisAPI.supportResolveTicket(ticketId, notes.trim());
        UI.toast('Ticket resolved', 'ok');
        renderAiSupport(host);
      } catch (e) { msg.textContent = e.message; }
    });

    box.querySelector('#ai-assign')?.addEventListener('click', async () => {
      try {
        const devs = await AegisAPI.supportDevelopers();
        if (!devs.length) { msg.textContent = 'No active developer accounts to assign.'; return; }
        const list = devs.map((d, i) => `${i + 1}. ${d.full_name} (${d.email})`).join('\n');
        const pick = window.prompt(`Assign to which developer?\n${list}\n\nEnter the number:`);
        const idx = Number(pick) - 1;
        if (!(idx >= 0 && idx < devs.length)) return;
        await AegisAPI.supportAssignDeveloper(ticketId, devs[idx].id);
        UI.toast('Assigned to ' + devs[idx].full_name, 'ok');
        renderAiSupport(host);
      } catch (e) { msg.textContent = e.message; }
    });
  }

  /* ------------------------------------------------------------------ *
   * findings (cross-scan)
   * ------------------------------------------------------------------ */
  async function renderFindings(host) {
    /* one lite request replaces the old 1 + 8 full ScanDetail fetches */
    const all = (await AegisAPI.findings(200))
      .map(f => ({ ...f, scanId: f.scan_id, scanTarget: f.scan_target }));
    const nScans = new Set(all.map(f => f.scanId)).size;

    const order = { critical: 0, high: 1, medium: 2, low: 3, info: 4 };
    all.sort((a, b) => order[a.severity] - order[b.severity]);
    const counts = UI.SEV.reduce((acc, s) => (acc[s] = all.filter(f => f.severity === s).length, acc), {});

    host.innerHTML = `<div class="view">
      <div class="panel">
        <div class="panel-head"><h3>${UI.icon('alert', 15)} All findings</h3>
          <span class="sub">${all.length} across ${nScans} scans</span></div>
        <div class="filters">
          <div class="row wrap" style="gap:6px" id="g-sev">
            <button class="chip on" data-sev="all">All <span class="n">${all.length}</span></button>
            ${UI.SEV.filter(s => counts[s]).map(s => `<button class="chip" data-sev="${s}">${s} <span class="n">${counts[s]}</span></button>`).join('')}
          </div>
          <div class="search">${UI.icon('search', 14)}<input id="g-search" placeholder="Search findings…"></div>
        </div>
        <div class="panel-body flush" id="g-list">
          ${all.length ? all.slice(0, 120).map(f => `
            <div class="list-row" data-scan="${f.scanId}">
              <i class="sev-dot sev-${f.severity}"></i>
              <div class="lr-main">
                <div class="lr-title">${UI.esc(f.title)}</div>
                <div class="lr-meta">
                  <span class="mono">${UI.esc(f.file)}:${f.line}</span> ·
                  ${UI.esc(f.scanTarget)} · ${UI.esc(f.cwe)}
                </div>
              </div>
              ${UI.sevBadge(f.severity)}
            </div>`).join('') : UI.empty('No findings yet', 'Run a scan to populate this list')}
        </div>
      </div>
    </div>`;

    host.querySelectorAll('[data-scan]').forEach(el => el.addEventListener('click', () => openScan(el.dataset.scan)));
    const apply = () => {
      const q = host.querySelector('#g-search').value.toLowerCase();
      const sev = host.querySelector('#g-sev .chip.on').dataset.sev;
      host.querySelectorAll('#g-list .list-row').forEach((row, i) => {
        const f = all[i];
        if (!f) return;
        const show = (sev === 'all' || f.severity === sev) &&
          (!q || `${f.title} ${f.file} ${f.cwe}`.toLowerCase().includes(q));
        row.style.display = show ? '' : 'none';
      });
    };
    host.querySelector('#g-search').addEventListener('input', apply);
    host.querySelectorAll('#g-sev .chip').forEach(c => c.addEventListener('click', () => {
      host.querySelectorAll('#g-sev .chip').forEach(x => x.classList.toggle('on', x === c));
      apply();
    }));
  }

  /* ------------------------------------------------------------------ *
   * projects
   * ------------------------------------------------------------------ */
  async function renderProjects(host) {
    const projects = await AegisAPI.projects();
    state.projects = projects;
    host.innerHTML = `<div class="view">
      <div class="grid g-split">
        <div class="panel">
          <div class="panel-head"><h3>${UI.icon('folder', 15)} Projects</h3>
            <span class="sub">${projects.length}</span></div>
          <div class="panel-body flush">
            ${projects.length ? projects.map(p => `
              <div class="list-row" style="cursor:default">
                <div class="avatar">${UI.esc(p.name.slice(0, 2).toUpperCase())}</div>
                <div class="lr-main">
                  <div class="lr-title">${UI.esc(p.name)}</div>
                  <div class="lr-meta">${p.scan_count} scans · ${p.open_findings} open findings</div>
                </div>
                ${p.latest_score != null ? UI.scoreChip(p.latest_score, p.latest_grade) : '<span class="hint">no scans</span>'}
                <button class="btn btn-sm" data-health="${p.id}" title="Health history">${UI.icon('chart', 13)} Health</button>
                <button class="btn btn-ghost btn-icon" data-del="${p.id}" title="Delete">${UI.icon('trash', 14)}</button>
              </div>`).join('') : UI.empty('No projects yet', 'Create one to group related scans')}
          </div>
          <div id="health-detail" class="hide" style="border-top:1px solid var(--border)"></div>
        </div>
        <div class="panel">
          <div class="panel-head"><h3>${UI.icon('plus', 15)} New project</h3></div>
          <div class="panel-body">
            <div class="field"><label for="p-name">Name</label>
              <input id="p-name" placeholder="Payments API"></div>
            <div class="field mt-16"><label for="p-desc">Description</label>
              <textarea id="p-desc" placeholder="What this service does…" style="min-height:70px"></textarea></div>
            <div class="field mt-16"><label for="p-lang">Primary language</label>
              <select id="p-lang">
                <option value="">Auto-detect</option>
                ${['Python','JavaScript','TypeScript','Java','C','C++','PHP','Ruby','Go','C#','Rust','Kotlin'].map(l => `<option>${l}</option>`).join('')}
              </select></div>
            <button class="btn btn-primary mt-16" id="create-project" style="width:100%">${UI.icon('plus', 14)} Create project</button>
          </div>
        </div>
      </div>
    </div>`;

    host.querySelector('#create-project').addEventListener('click', async () => {
      const name = host.querySelector('#p-name').value.trim();
      if (!name) return UI.toast('Give the project a name', 'err');
      try {
        await AegisAPI.createProject(name, host.querySelector('#p-desc').value || null,
          host.querySelector('#p-lang').value || null);
        UI.toast('Project created', 'ok');
        renderProjects(host);
      } catch (e) { UI.toast(e.message, 'err'); }
    });

    host.querySelectorAll('[data-del]').forEach(btn => btn.addEventListener('click', async () => {
      if (!confirm('Delete this project and all its scans?')) return;
      try { await AegisAPI.deleteProject(btn.dataset.del); UI.toast('Deleted', 'ok'); renderProjects(host); }
      catch (e) { UI.toast(e.message, 'err'); }
    }));

    host.querySelectorAll('[data-health]').forEach(btn => btn.addEventListener('click', async () => {
      const box = host.querySelector('#health-detail');
      if (!box.classList.contains('hide') && box.dataset.for === btn.dataset.health) {
        box.classList.add('hide'); return;
      }
      box.dataset.for = btn.dataset.health;
      box.classList.remove('hide');
      box.innerHTML = `<div style="padding:12px 16px">${UI.skeletonRows(2)}</div>`;
      try {
        const hist = await AegisAPI.projectHealth(btn.dataset.health);
        box.innerHTML = hist.length ? `
          <div style="padding:10px 16px 4px" class="section-label">Health score history (PDF M11)</div>
          <div style="padding:0 16px 12px">
            ${hist.map(h => `
              <div class="row between" style="padding:7px 0;border-bottom:1px dashed var(--border)">
                <span class="row" style="gap:8px">${UI.scoreChip(h.score, h.grade)}</span>
                <span class="hint">${UI.timeAgo(h.computed_at)}</span>
              </div>`).join('')}
          </div>`
          : `<div style="padding:14px 16px" class="hint">No health scores yet — attach scans to this project.</div>`;
      } catch (e) { box.innerHTML = `<div style="padding:14px 16px" class="hint">${UI.esc(e.message)}</div>`; }
    }));
  }

  /* ------------------------------------------------------------------ *
   * support tickets (PDF M4)
   * ------------------------------------------------------------------ */
  const TICKET_STATUSES = ['open', 'responded', 'forwarded', 'closed'];

  async function renderTickets(host) {
    const tickets = await AegisAPI.tickets();
    const user = AegisAPI.user() || {};
    const isSupport = user.role === 'support' || user.role === 'admin' || user.role === 'super_admin';
    state.tickets = tickets;

    host.innerHTML = `<div class="view">
      <div class="grid g-split">
        <div class="panel">
          <div class="panel-head"><h3>${UI.icon('clock', 15)} ${isSupport ? 'Ticket queue' : 'My tickets'}</h3>
            <span class="sub">${tickets.length} total</span></div>
          <div class="panel-body flush" id="ticket-list">
            ${tickets.length ? tickets.map(t => `
              <div class="list-row" data-ticket="${t.id}" style="align-items:flex-start">
                <span class="badge" style="--sc:${t.status === 'closed' ? 'var(--text-mute)' : t.status === 'responded' ? 'var(--good)' : t.status === 'forwarded' ? 'var(--medium)' : 'var(--high)'};flex:none">${UI.esc(t.status)}</span>
                <div class="lr-main">
                  <div class="lr-title">${UI.esc(t.subject)}</div>
                  <div class="lr-meta">${isSupport ? `${UI.esc(t.creator_name || t.creator_email)} · ` : ''}${UI.timeAgo(t.created_at)}</div>
                </div>
                <span class="chev">${UI.icon('chev', 14)}</span>
              </div>`).join('') : UI.empty('No tickets', 'Raise a request with the form on the right')}
          </div>
        </div>
        <div class="panel" style="align-self:start">
          <div class="panel-head"><h3>${UI.icon('plus', 15)} New ticket</h3></div>
          <div class="panel-body">
            <div class="field"><label for="t-subject">Subject</label>
              <input id="t-subject" placeholder="ZIP upload fails with 500" maxlength="255"></div>
            <div class="field mt-16"><label for="t-message">Message</label>
              <textarea id="t-message" style="min-height:110px" maxlength="5000"
                placeholder="Describe what happened, what you expected…"></textarea></div>
            <button class="btn btn-primary mt-16" id="t-create" style="width:100%">${UI.icon('plus', 14)} Submit ticket</button>
            <div class="hint mt-8">Support staff can respond, forward and close tickets.</div>
          </div>
        </div>
      </div>
      <div id="ticket-detail" class="mt-16"></div>
    </div>`;

    host.querySelector('#t-create').addEventListener('click', async () => {
      const subject = host.querySelector('#t-subject').value.trim();
      const message = host.querySelector('#t-message').value.trim();
      if (subject.length < 3 || !message) return UI.toast('Subject (3+ chars) and message are required', 'err');
      try {
        await AegisAPI.createTicket(subject, message);
        UI.toast('Ticket submitted', 'ok');
        renderTickets(host);
      } catch (e) { UI.toast(e.message, 'err'); }
    });

    host.querySelectorAll('[data-ticket]').forEach(row =>
      row.addEventListener('click', () => openTicket(row.dataset.ticket, host)));
  }

  async function openTicket(id, host) {
    let t;
    try { t = await AegisAPI.ticket(id); }
    catch (e) { return UI.toast(e.message, 'err'); }
    const user = AegisAPI.user() || {};
    const isSupport = user.role === 'support' || user.role === 'admin' || user.role === 'super_admin';
    const canRespond = isSupport && t.status !== 'closed';
    const box = host.querySelector('#ticket-detail');
    box.innerHTML = `
      <div class="panel">
        <div class="panel-head">
          <h3>${UI.esc(t.subject)}</h3>
          <span class="badge" style="margin-left:8px;--sc:${t.status === 'closed' ? 'var(--text-mute)' : 'var(--high)'}">${UI.esc(t.status)}</span>
          <span class="sub" style="margin-left:auto">${UI.esc(t.creator_name || t.creator_email)} · ${UI.timeAgo(t.created_at)}</span>
        </div>
        <div class="panel-body">
          <div class="section-label">Message</div>
          <div class="prose">${UI.esc(t.message)}</div>
          ${t.response ? `<div class="section-label mt-16">Support response</div>
            <div class="prose">${UI.esc(t.response)}</div>
            <div class="hint mt-8">by ${UI.esc(t.assigned_to_name || 'support')} · ${UI.timeAgo(t.updated_at || t.created_at)}</div>` : ''}
          ${canRespond ? `
            <div class="sep"></div>
            <div class="field"><label for="t-response">Respond</label>
              <textarea id="t-response" style="min-height:80px" maxlength="5000"
                placeholder="Reply to the ticket…">${UI.esc(t.response || '')}</textarea></div>
            <div class="row mt-16 wrap" style="gap:8px">
              <button class="btn btn-primary" id="t-respond">${UI.icon('check', 14)} Send response</button>
              <select id="t-status" style="max-width:170px">
                ${TICKET_STATUSES.map(s => `<option value="${s}" ${s === t.status ? 'selected' : ''}>Status: ${s}</option>`).join('')}
              </select>
              <button class="btn" id="t-set-status">Update status</button>
            </div>` : ''}
          ${!isSupport && t.status !== 'closed' ? `
            <div class="sep"></div>
            <div class="field"><label for="t-user-reply">Reply to support</label>
              <textarea id="t-user-reply" style="min-height:80px" maxlength="5000"
                placeholder="Add details or answer the support team's questions…"></textarea></div>
            <div class="row mt-16 wrap" style="gap:8px">
              <button class="btn btn-primary" id="t-send-reply">${UI.icon('send', 14)} Send reply</button>
              <button class="btn" id="t-user-close">${UI.icon('check', 14)} Close ticket (resolved)</button>
            </div>
            <div class="hint mt-8">Closing tells support your issue is resolved. Support keeps the full history.</div>`
            : !isSupport ? `<div class="hint mt-16">Support staff will respond — you will get a notification.</div>` : ''}
        </div>
      </div>`;
    box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });

    const sendReplyBtn = box.querySelector('#t-send-reply');
    if (sendReplyBtn) sendReplyBtn.addEventListener('click', async () => {
      const body = box.querySelector('#t-user-reply').value.trim();
      if (!body) return UI.toast('Write a reply first', 'err');
      try {
        await AegisAPI.ticketUserMessage(t.id, body);
        UI.toast('Reply sent to support', 'ok');
        renderTickets(host);
      } catch (e) { UI.toast(e.message, 'err'); }
    });
    const userCloseBtn = box.querySelector('#t-user-close');
    if (userCloseBtn) userCloseBtn.addEventListener('click', async () => {
      const note = box.querySelector('#t-user-reply').value.trim();
      try {
        if (note) await AegisAPI.ticketUserMessage(t.id, note);
        await AegisAPI.closeOwnTicket(t.id);
        UI.toast('Ticket closed — marked as resolved', 'ok');
        renderTickets(host);
      } catch (e) { UI.toast(e.message, 'err'); }
    });

    const respondBtn = box.querySelector('#t-respond');
    if (respondBtn) respondBtn.addEventListener('click', async () => {
      const response = box.querySelector('#t-response').value.trim();
      if (!response) return UI.toast('Write a response first', 'err');
      try {
        await AegisAPI.respondTicket(t.id, response);
        UI.toast('Response sent', 'ok');
        renderTickets(host);
      } catch (e) { UI.toast(e.message, 'err'); }
    });
    const statusBtn = box.querySelector('#t-set-status');
    if (statusBtn) statusBtn.addEventListener('click', async () => {
      const status = box.querySelector('#t-status').value;
      try {
        await AegisAPI.ticketStatus(t.id, status);
        UI.toast(`Status → ${status}`, 'ok');
        renderTickets(host);
      } catch (e) { UI.toast(e.message, 'err'); }
    });
  }

  /* ------------------------------------------------------------------ *
   * notifications (PDF M14)
   * ------------------------------------------------------------------ */
  async function renderNotifications(host) {
    const box = await AegisAPI.notifications();
    host.innerHTML = `<div class="view">
      <div class="panel">
        <div class="panel-head"><h3>${UI.icon('alert', 15)} Notifications</h3>
          <span class="sub">${box.unread} unread · ${box.items.length} shown</span>
          <button class="btn btn-sm" id="n-all" style="margin-left:auto" ${box.unread ? '' : 'disabled'}>
            ${UI.icon('check', 13)} Mark all read</button></div>
        <div class="panel-body flush" id="n-list">
          ${box.items.length ? box.items.map(n => `
            <div class="list-row" data-notif="${n.id}" data-scan="${n.scan_id || ''}" style="cursor:${n.scan_id ? 'pointer' : 'default'};${n.is_read ? 'opacity:.55' : ''}">
              <i class="sev-dot" style="background:${n.is_read ? 'var(--text-mute)' : 'var(--accent)'};flex:none"></i>
              <div class="lr-main">
                <div class="lr-title">${UI.esc(n.title)} ${n.is_read ? '' : '<span class="badge" style="--sc:var(--accent)">new</span>'}</div>
                <div class="lr-meta">${UI.esc(n.message)} · ${UI.timeAgo(n.created_at)}</div>
              </div>
              ${n.scan_id ? `<span class="chev">${UI.icon('chev', 14)}</span>` : ''}
            </div>`).join('') : UI.empty('No notifications yet', 'Run a scan or open a ticket to get updates')}
        </div>
      </div>
    </div>`;

    host.querySelector('#n-all').addEventListener('click', async () => {
      try { await AegisAPI.markAllNotificationsRead(); UI.toast('All marked read', 'ok'); renderNotifications(host); refreshBell(); }
      catch (e) { UI.toast(e.message, 'err'); }
    });
    host.querySelectorAll('[data-notif]').forEach(row => row.addEventListener('click', async () => {
      const scanId = row.dataset.scan;
      try {
        if (!row.dataset.read) { await AegisAPI.markNotificationRead(row.dataset.notif); row.dataset.read = '1'; refreshBell(); }
        if (scanId) openScan(scanId);
      } catch (e) { UI.toast(e.message, 'err'); }
    }));
  }

  /* ------------------------------------------------------------------ *
   * admin console (PDF M2)
   * ------------------------------------------------------------------ */

  /* Developer Management (Super Admin only — enforced server-side). */
  const DEV_PERM_CATALOG = {
    'projects.read': 'View assigned projects', 'projects.manage': 'Manage assigned projects',
    'scans.read': 'View assigned scans', 'scans.manage': 'Run scans on assigned projects',
    'reports.read': 'View reports', 'tickets.ai_support': 'Assigned support requests',
    'ai.diagnostics.read': 'AI diagnostics (sanitized)', 'ai.config.own': 'Own AI configuration',
    'reviews.perform': 'Review security findings', 'reviews.request.own': 'Request reviews of own scans',
  };
  let adminDevFilter = 'all';

  function permChecklist(selected) {
    const sel = new Set(selected || []);
    return Object.entries(DEV_PERM_CATALOG).map(([v, label]) =>
      `<label><input type="checkbox" name="devperm" value="${v}" ${sel.has(v) ? 'checked' : ''}> ${label} <span class="hint">(${v})</span></label>`).join('');
  }
  function collectDevPerms(root) {
    return [...root.querySelectorAll('input[name="devperm"]:checked')].map(i => i.value);
  }

  async function devAction(action, id, perms, who) {
    try {
      if (action === 'approve') {
        if (!(await UI.ask('Approve developer?', `Approve ${who || ''}? ${perms ? `With ${perms.length} permission(s)` : 'Role defaults apply.'}`, 'Approve'))) return false;
        await AegisAPI.approveDeveloper(id, { permissions: perms });
        UI.toast('Developer approved', 'ok');
      } else if (action === 'permissions') {
        await AegisAPI.setDeveloperPermissions(id, perms || []);
        UI.toast('Permissions updated', 'ok');
      } else if (action === 'reject') {
        const note = await UI.prompt('Reject application', 'Reason shown to the applicant (optional):');
        if (note === null) return false;
        if (!(await UI.ask('Reject this application?', note || 'No reason given.', 'Reject'))) return false;
        await AegisAPI.rejectDeveloper(id, note);
        UI.toast('Application rejected', 'ok');
      } else if (action === 'info_required') {
        const note = await UI.prompt('Request more information', 'What should the applicant add?');
        if (note === null) return false;
        if (!(await UI.ask('Request more information?', note || 'No note.', 'Send'))) return false;
        await AegisAPI.developerInfoRequired(id, note);
        UI.toast('Information requested', 'ok');
      } else if (action === 'suspend') {
        if (!(await UI.ask('Suspend this developer?', `Suspend ${who || ''}? Developer tools lock immediately; the account stays usable as a normal user.`, 'Suspend'))) return false;
        await AegisAPI.suspendDeveloper(id);
        UI.toast('Developer suspended', 'ok');
      } else if (action === 'reactivate') {
        if (!(await UI.ask('Reactivate this developer?', `Restore ${who || ''}'s previous permission set.`, 'Reactivate'))) return false;
        await AegisAPI.reactivateDeveloper(id);
        UI.toast('Developer reactivated', 'ok');
      } else if (action === 'revoke_permissions') {
        if (!(await UI.ask('Revoke all developer access?', `Revoke ${who || ''}? Role returns to User; the applicant may re-apply.`, 'Revoke'))) return false;
        await AegisAPI.revokeDeveloper(id);
        UI.toast('Developer access revoked', 'ok');
      } else return false;
      return true;
    } catch (e) {
      UI.toast(e.message || 'Action failed', 'err');
      return false;
    }
  }

  async function openDeveloperDetail(reqId, host) {
    const detail = await AegisAPI.adminDeveloperDetail(reqId);
    const u = detail.user || {};
    const prof = detail.profile || {};
    const line = (k, v) => v ? `<div><b>${k}:</b> ${UI.esc(v)}</div>` : '';
    const acts = (detail.history || []).map(h =>
      `<div class="list-row"><span class="badge">${UI.esc(h.action)}</span>
       <div class="lr-main"><div class="lr-title">${UI.esc(h.reason || '')}</div>
       <div class="lr-meta">${UI.esc(h.actor_email || 'system')} \u00b7 ${UI.esc(new Date(h.created_at).toLocaleString())}</div></div></div>`).join('')
      || '<div class="hint">No recorded events.</div>';
    const meNow = AegisAPI.user() || {};
    const canAct = meNow.role === 'super_admin' && u.id !== meNow.id;
    host.innerHTML = `<div class="view">
      <div class="row"><button class="btn btn-ghost btn-sm" data-dev-back>\u2190 Back to developer management</button></div>
      <div class="panel mt-16"><div class="panel-head"><h3>${UI.esc(u.full_name || 'Developer')} \u00b7 ${UI.esc(u.email || '')}</h3>
        <span class="sub">${UI.esc(detail.status)} \u00b7 requested role: ${UI.esc(detail.requested_role || '\u2014')}</span></div>
        <div class="panel-body">
          ${line('Headline', prof.headline)}${line('Introduction', prof.introduction)}
          ${line('Skills', prof.skills)}${line('Expertise', prof.expertise)}
          ${line('Experience level', prof.experience_level)}
          ${line('Portfolio', prof.portfolio_url)}${line('LinkedIn', prof.linkedin_url)}
          ${line('Organization', prof.organization)}${line('Country', prof.country)}
          ${line('Review note', detail.note)}
          <div class="mt-16"><b>Requested permissions:</b> ${(detail.requested_permissions || []).length
            ? (detail.requested_permissions || []).map(x => `<span class="chip">${UI.esc(x)}</span>`).join(' ')
            : '<span class="hint">none requested (role defaults apply on approval)</span>'}</div>
          <div class="mt-8"><b>Effective permissions now:</b> ${(detail.effective_permissions || []).map(x => `<span class="chip">${UI.esc(x)}</span>`).join(' ') || '\u2014'}</div>
          ${canAct ? `<div class="mt-16"><b>Permissions to grant on approval / update:</b>
            <div style="display:grid;grid-template-columns:1fr 1fr;gap:2px 14px" id="dev-detail-perms">${permChecklist(detail.effective_permissions)}</div></div>` : ''}
        </div></div>
      <div class="panel mt-16"><div class="panel-head"><h3>Approval history</h3></div>
        <div class="panel-body">${acts}</div></div>
      ${canAct ? `<div class="row mt-16" style="flex-wrap:wrap;gap:8px">
        <button class="btn btn-primary btn-sm" data-dev-act="approve" data-req-id="${UI.esc(detail.id)}">Approve</button>
        <button class="btn btn-ghost btn-sm" data-dev-act="reject" data-req-id="${UI.esc(detail.id)}">Reject</button>
        <button class="btn btn-ghost btn-sm" data-dev-act="info_required" data-req-id="${UI.esc(detail.id)}">Request info</button>
        <button class="btn btn-ghost btn-sm" data-dev-act="permissions" data-req-id="${UI.esc(detail.id)}">Update permissions</button>
        <button class="btn btn-ghost btn-sm" data-dev-act="suspend" data-req-id="${UI.esc(detail.id)}">Suspend</button>
        <button class="btn btn-ghost btn-sm" data-dev-act="reactivate" data-req-id="${UI.esc(detail.id)}">Reactivate</button>
        <button class="btn btn-ghost btn-sm" data-dev-act="revoke_permissions" data-req-id="${UI.esc(detail.id)}">Revoke all</button>
      </div>` : '<div class="hint mt-16">Only a Super Admin can change developer access (your own application is read-only).</div>'}
    </div>`;
    const back = host.querySelector('[data-dev-back]');
    if (back) back.addEventListener('click', () => renderAdmin(host));
    const permBox = host.querySelector('#dev-detail-perms');
    host.querySelectorAll('[data-dev-act]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const id = btn.dataset.reqId;
        const perms = permBox ? collectDevPerms(permBox) : null;
        const ok = await devAction(btn.dataset.devAct, id, perms, u.full_name || 'this developer');
        if (ok) openDeveloperDetail(id, host).catch(() => renderAdmin(host));
      });
    });
  }

  async function adminDeveloperTab(body) {
    const host = body.closest('.view') || body;
    const [reqs, counts] = await Promise.all([
      AegisAPI.adminDeveloperRequests(), AegisAPI.adminDeveloperSummary(),
    ]);
    const meNow = AegisAPI.user() || {};
    const stat = (label, n) => `<div class="panel"><div class="panel-body"><div style="font-size:24px;font-weight:700">${n}</div><div class="hint">${label}</div></div></div>`;
    const statusChip = (r) => {
      const s = r.status;
      if (s === 'approved') {
        const n = (r.effective_permissions || []).length;
        return `<span class="badge" style="--sc:var(--good)">approved \u00b7 ${n} perm${n === 1 ? '' : 's'}</span>`;
      }
      const colors = { pending: 'var(--accent)', rejected: 'var(--critical)', suspended: 'var(--medium)', revoked: 'var(--critical)', info_required: 'var(--medium)' };
      return `<span class="badge" style="--sc:${colors[s] || 'var(--text-mute)'}">${UI.esc(s)}</span>`;
    };
    const actionBtns = (r) => {
      if (r.user.id === meNow.id) return '<span class="hint">own request \u2014 read only</span>';
      const b = (act, label, cls) => `<button class="btn ${cls || 'btn-ghost'} btn-sm" data-dev-act="${act}" data-req-id="${UI.esc(r.id)}">${label}</button>`;
      if (r.status === 'pending' || r.status === 'info_required') return b('approve', 'Approve', 'btn-primary') + b('reject', 'Reject') + b('info_required', 'Info');
      if (r.status === 'approved') return b('permissions', 'Permissions') + b('suspend', 'Suspend') + b('revoke_permissions', 'Revoke');
      if (r.status === 'suspended') return b('reactivate', 'Reactivate', 'btn-primary') + b('revoke_permissions', 'Revoke');
      return b('approve', 'Approve', 'btn-primary');
    };
    const filters = ['all', 'pending', 'approved', 'rejected', 'suspended', 'revoked'];
    const visible = adminDevFilter === 'all' ? reqs : reqs.filter(r => r.status === adminDevFilter);
    body.innerHTML = `
      <div class="grid g-ARCHITECTURE" style="grid-template-columns:repeat(5,1fr);gap:10px">
        ${stat('Total developers', counts.total_developers)}${stat('Pending requests', counts.pending_requests)}
        ${stat('Approved', counts.approved_developers)}${stat('Rejected', counts.rejected_requests)}
        ${stat('Suspended', counts.suspended_developers)}
      </div>
      <div class="row mt-16" style="flex-wrap:wrap;gap:6px">
        ${filters.map(f => `<button class="btn ${adminDevFilter === f ? 'btn-primary' : 'btn-ghost'} btn-sm" data-dev-filter="${f}">${f === 'all' ? 'All' : f}</button>`).join('')}
      </div>
      <div class="panel mt-16"><div class="panel-body flush">
        ${visible.length ? `<table class="table"><thead><tr>
          <th>Name</th><th>Email</th><th>Registration date</th><th>Profile</th>
          <th>Requested role</th><th>Status</th><th>Requested permissions</th><th>Actions</th></tr></thead>
          <tbody>${visible.map(r => `<tr>
            <td>${UI.esc(r.user.full_name)}</td><td>${UI.esc(r.user.email)}</td>
            <td>${UI.esc(new Date(r.created_at).toLocaleDateString())}</td>
            <td>${UI.esc(r.headline || '')}${r.skills ? `<div class="hint">${UI.esc(r.skills)}</div>` : ''}</td>
            <td>${UI.esc(r.requested_role || 'developer')}</td>
            <td>${statusChip(r)}</td>
            <td>${(r.requested_permissions || []).map(x => `<span class="chip">${UI.esc(x)}</span>`).join(' ') || '<span class="hint">defaults</span>'}</td>
            <td><div class="row" style="flex-wrap:wrap;gap:4px">
              <button class="btn btn-ghost btn-sm" data-dev-view="${UI.esc(r.id)}">View profile</button>${actionBtns(r)}
            </div></td></tr>`).join('')}</tbody></table>`
          : UI.empty('No developer requests', `Nothing with status \u201c${adminDevFilter}\u201d.`) }
      </div></div>`;
    body.querySelectorAll('[data-dev-filter]').forEach(bn =>
      bn.addEventListener('click', () => { adminDevFilter = bn.dataset.devFilter; adminDeveloperTab(body); }));
    body.querySelectorAll('[data-dev-view]').forEach(bn =>
      bn.addEventListener('click', () => openDeveloperDetail(bn.dataset.devView, host).catch(e => UI.toast(e.message || 'Could not load', 'err'))));
    body.querySelectorAll('[data-dev-act]').forEach(bn =>
      bn.addEventListener('click', async () => {
        const action = bn.dataset.devAct; const id = bn.dataset.reqId;
        const row = (reqs || []).find(r => r.id === id);
        const who = row ? `${row.user.full_name} (${row.user.email})` : '';
        if (action === 'permissions') {
          openDeveloperDetail(id, host).catch(() => {});
          return;
        }
        let perms = null;
        if (action === 'approve') {
          perms = (row && row.requested_permissions && row.requested_permissions.length)
            ? row.requested_permissions : null;
          if (perms && !(await UI.ask('Approve developer?', `Approve ${who}? Requested permissions: ${perms.join(', ')}. Open the profile to adjust them first.`, 'Approve'))) return;
        }
        const ok = await devAction(action, id, perms, who);
        if (ok) adminDeveloperTab(body);
      }));
  }

  async function renderAdmin(host) {
    const user = AegisAPI.user() || {};
    if (user.role !== 'admin' && user.role !== 'super_admin') {
      host.innerHTML = `<div class="view">${UI.empty('Admin privileges required', 'Your role is ' + (user.role || 'unknown'))}</div>`;
      return;
    }
    state.adminTab = state.adminTab || 'overview';
    host.innerHTML = `<div class="view">
      <div class="tabs" id="admin-tabs" style="margin-bottom:14px">
        <button class="tab" data-tab="overview">Overview</button>
        <button class="tab" data-tab="users">Users &amp; roles</button>
        <button class="tab" data-tab="developers">Developers</button>
        <button class="tab" data-tab="projects">Projects</button>
        <button class="tab" data-tab="reports">Reports</button>
        <button class="tab" data-tab="logs">Activity</button>
        <button class="tab" data-tab="tickets">Tickets</button>
        <button class="tab" data-tab="scans">Analysis</button>
        <button class="tab" data-tab="languages">Languages</button>
      </div>
      <p style="margin:0 0 12px"><a href="/admin">Open the standalone Admin Panel (/admin) →</a></p>
      <div id="admin-body">${UI.skeletonRows(5)}</div>
    </div>`;
    const body = host.querySelector('#admin-body');
    const tabs = host.querySelectorAll('#admin-tabs .tab');
    const show = async (tab) => {
      state.adminTab = tab;
      tabs.forEach(b => b.classList.toggle('on', b.dataset.tab === tab));
      body.innerHTML = UI.skeletonRows(5);
      try {
        if (tab === 'overview') await adminOverviewTab(body);
        else if (tab === 'users') await adminUsers(body);
        else if (tab === 'developers') await adminDeveloperTab(body);
        else if (tab === 'languages') await adminLanguages(body);
        else if (tab === 'scans') await adminScans(body);
        else if (tab === 'projects') await adminProjects(body);
        else if (tab === 'logs') await adminLogs(body);
        else if (tab === 'tickets') await adminTickets(body);
        else if (tab === 'reports') await adminReports(body);
      } catch (e) { body.innerHTML = UI.empty('Could not load', e.message); }
    };
    tabs.forEach(b => b.addEventListener('click', () => show(b.dataset.tab)));
    await show(state.adminTab);
  }

  async function adminUsers(body) {
    const users = await AegisAPI.adminUsers();
    body.innerHTML = `<div class="panel"><div class="panel-head"><h3>${users.length} users</h3></div>
      <div class="panel-body flush">
        ${users.map(u => `
          <div class="list-row" style="cursor:default">
            <div class="avatar">${UI.esc((u.full_name || 'U').slice(0, 1).toUpperCase())}</div>
            <div class="lr-main">
              <div class="lr-title">${UI.esc(u.full_name)} ${u.is_active ? '' : '<span class="badge" style="--sc:var(--critical)">disabled</span>'}</div>
              <div class="lr-meta">${UI.esc(u.email)} · joined ${new Date(u.created_at).toLocaleDateString()}</div>
            </div>
            <select data-role-for="${u.id}" style="max-width:150px">
              ${['user', 'developer', 'support', 'admin'].map(r =>
                `<option value="${r}" ${u.role === r ? 'selected' : ''}>${r}</option>`).join('')}
            </select>
            <button class="btn btn-sm" data-toggle-for="${u.id}" data-active="${u.is_active}">
              ${u.is_active ? 'Disable' : 'Enable'}</button>
            <button class="btn btn-sm btn-ghost" data-reset-for="${u.id}" data-email="${UI.esc(u.email)}"
              title="Set a new password for this user">Reset password</button>
          </div>`).join('')}
      </div></div>`;
    const me = AegisAPI.user() || {};
    body.querySelectorAll('[data-role-for]').forEach(sel => sel.addEventListener('change', async () => {
      if (sel.dataset.roleFor === me.id) { UI.toast('You cannot change your own role', 'err'); return renderAdmin(body.closest('.view').parentElement); }
      try {
        await AegisAPI.adminUpdateUser(sel.dataset.roleFor, { role: sel.value });
        UI.toast(`Role → ${sel.value}`, 'ok');
      } catch (e) { UI.toast(e.message, 'err'); renderAdmin(body.closest('.view').parentElement); }
    }));
    body.querySelectorAll('[data-toggle-for]').forEach(btn => btn.addEventListener('click', async () => {
      if (btn.dataset.toggleFor === me.id) return UI.toast('You cannot deactivate your own account', 'err');
      try {
        await AegisAPI.adminUpdateUser(btn.dataset.toggleFor, { is_active: btn.dataset.active !== 'true' });
        UI.toast('Updated', 'ok');
        renderAdmin(body.closest('.view').parentElement);
      } catch (e) { UI.toast(e.message, 'err'); }
    }));
    body.querySelectorAll('[data-reset-for]').forEach(btn => btn.addEventListener('click', async () => {
      const pw = await UI.ask({
        title: 'Reset password',
        label: `New password for ${btn.dataset.email}`,
        type: 'password', placeholder: 'At least 8 characters', confirm: 'Reset password',
      });
      if (pw === null) return;
      if (pw.length < 8) return UI.toast('Password must be at least 8 characters', 'err');
      try {
        await AegisAPI.adminUpdateUser(btn.dataset.resetFor, { password: pw });
        UI.toast(`Password reset for ${btn.dataset.email}`, 'ok');
      } catch (e) { UI.toast(e.message, 'err'); }
    }));
  }

  async function adminLanguages(body) {
    const rows = await AegisAPI.languages(false);
    body.innerHTML = `<div class="grid g-split">
      <div class="panel"><div class="panel-head"><h3>${rows.length} languages</h3>
        <span class="sub">disabled = hidden from upload selection</span></div>
        <div class="panel-body flush">
          ${rows.map(l => `
            <div class="list-row" style="cursor:default">
              <div class="lr-main">
                <div class="lr-title">${UI.esc(l.name)} ${l.enabled ? '' : '<span class="badge" style="--sc:var(--critical)">disabled</span>'}</div>
                <div class="lr-meta mono">${UI.esc(l.file_extensions || '—')}</div>
              </div>
              <button class="btn btn-sm" data-lang-toggle="${l.id}" data-enabled="${l.enabled}">
                ${l.enabled ? 'Disable' : 'Enable'}</button>
              <button class="btn btn-ghost btn-icon" data-lang-del="${l.id}" title="Remove">${UI.icon('trash', 14)}</button>
            </div>`).join('')}
        </div></div>
      <div class="panel" style="align-self:start"><div class="panel-head"><h3>Add engine language</h3></div>
        <div class="panel-body">
          <div class="field"><label for="l-name">Language name</label>
            <input id="l-name" placeholder="python"></div>
          <div class="field mt-16"><label for="l-ext">File extensions</label>
            <input id="l-ext" class="input-mono" placeholder=".py,.pyw"></div>
          <button class="btn btn-primary mt-16" id="l-add" style="width:100%">Add language</button>
          <div class="hint mt-8">Only languages the engine can analyse are accepted — adding an unknown language is refused by the server.</div>
        </div></div>
    </div>`;
    body.querySelectorAll('[data-lang-toggle]').forEach(btn => btn.addEventListener('click', async () => {
      try {
        await AegisAPI.updateLanguage(btn.dataset.langToggle, { enabled: btn.dataset.enabled !== 'true' });
        UI.toast('Updated', 'ok'); renderAdmin(body.closest('.view').parentElement);
      } catch (e) { UI.toast(e.message, 'err'); }
    }));
    body.querySelectorAll('[data-lang-del]').forEach(btn => btn.addEventListener('click', async () => {
      if (!confirm('Remove this language from the selection list?')) return;
      try { await AegisAPI.deleteLanguage(btn.dataset.langDel); UI.toast('Removed', 'ok'); renderAdmin(body.closest('.view').parentElement); }
      catch (e) { UI.toast(e.message, 'err'); }
    }));
    body.querySelector('#l-add').addEventListener('click', async () => {
      const name = body.querySelector('#l-name').value.trim();
      const ext = body.querySelector('#l-ext').value.trim();
      if (!name) return UI.toast('Enter a language name', 'err');
      try {
        await AegisAPI.createLanguage(name, ext);
        UI.toast('Language added', 'ok'); renderAdmin(body.closest('.view').parentElement);
      } catch (e) { UI.toast(e.message, 'err'); }
    });
  }

  async function adminScans(body) {
    const rows = await AegisAPI.adminScans();
    body.innerHTML = `<div class="panel"><div class="panel-head"><h3>Analysis records</h3>
      <span class="sub">${rows.length} scans across all users</span></div>
      <div class="panel-body flush">
        ${rows.length ? rows.map(s => `
          <div class="list-row" data-scan="${s.id}">
            ${UI.scoreChip(s.score, s.grade)}
            <div class="lr-main">
              <div class="lr-title">${UI.esc(s.target)}</div>
              <div class="lr-meta">${UI.esc(s.owner_email)} · ${s.n_critical} critical · ${s.n_high} high · ${s.files_scanned} files · ${UI.timeAgo(s.created_at)}</div>
            </div>
            <span class="chev">${UI.icon('chev', 14)}</span>
          </div>`).join('') : UI.empty('No scans yet')}
      </div></div>`;
    body.querySelectorAll('[data-scan]').forEach(el => el.addEventListener('click', () => openScan(el.dataset.scan)));
  }

  async function adminProjects(body) {
    const rows = await AegisAPI.adminProjects();
    body.innerHTML = `<div class="panel"><div class="panel-head"><h3>Projects</h3>
      <span class="sub">${rows.length} across all users</span></div>
      <div class="panel-body flush">
        ${rows.length ? rows.map(p => `
          <div class="list-row" style="cursor:default">
            <div class="lr-main">
              <div class="lr-title">${UI.esc(p.name)}</div>
              <div class="lr-meta">${UI.esc(p.owner_name)} (${UI.esc(p.owner_email)}) · ${p.scan_count} scans${p.language ? ' · ' + UI.esc(p.language) : ''}</div>
            </div>
            <span class="hint">${UI.timeAgo(p.created_at)}</span>
          </div>`).join('') : UI.empty('No projects yet')}
      </div></div>`;
  }

  async function adminLogs(body) {
    const rows = await AegisAPI.adminLogs();
    body.innerHTML = `<div class="panel"><div class="panel-head"><h3>System activity</h3>
      <span class="sub">${rows.length} events</span></div>
      <div class="panel-body flush">
        ${rows.length ? rows.map(l => `
          <div class="list-row" style="cursor:default">
            <span class="badge" style="--sc:var(--accent);flex:none;max-width:170px;overflow:hidden;text-overflow:ellipsis">${UI.esc(l.action)}</span>
            <div class="lr-main">
              <div class="lr-title" style="font-size:12.5px">${UI.esc(l.details)}</div>
              <div class="lr-meta">${UI.esc(l.actor_email || 'system')}${l.ip_address ? ' · ' + UI.esc(l.ip_address) : ''} · ${UI.timeAgo(l.created_at)}</div>
            </div>
          </div>`).join('') : UI.empty('No activity recorded yet')}
      </div></div>`;
  }

  async function adminTickets(body) {
    const rows = await AegisAPI.adminTickets();
    body.innerHTML = `<div class="panel"><div class="panel-head"><h3>All tickets</h3>
      <span class="sub">${rows.length} total</span></div>
      <div class="panel-body flush">
        ${rows.length ? rows.map(t => `
          <div class="list-row" style="cursor:default">
            <span class="badge" style="--sc:${t.status === 'closed' ? 'var(--text-mute)' : 'var(--high)'};flex:none">${UI.esc(t.status)}</span>
            <div class="lr-main">
              <div class="lr-title">${UI.esc(t.subject)}</div>
              <div class="lr-meta">${UI.esc(t.creator_name || t.creator_email)} · ${UI.timeAgo(t.created_at)}</div>
            </div>
          </div>`).join('') : UI.empty('No tickets')}
      </div></div>`;
  }

  /* admin console — platform overview (stats, roles, activity, tickets) */
  async function adminOverviewTab(body) {
    const [ov, users, logs, tickets] = await Promise.all([
      AegisAPI.adminOverview(), AegisAPI.adminUsers(),
      AegisAPI.adminLogs(), AegisAPI.adminTickets(),
    ]);
    const roles = { admin: 0, developer: 0, support: 0, user: 0 };
    users.forEach(u => { roles[u.role] = (roles[u.role] || 0) + 1; });
    const open = tickets.filter(t => t.status !== 'closed');
    const roleBar = ['admin', 'developer', 'support', 'user'].map(r => [r, roles[r], 'var(--accent)']);
    body.innerHTML = `
      <div class="grid g-4">
        ${statTile('Users', ov.users, `${roles.admin} admin · ${roles.developer} developer · ${roles.support} support`, 'shield')}
        ${statTile('Scans', ov.scans, `avg score ${ov.avg_score} / 100`, 'chart')}
        ${statTile('Findings', ov.findings, `${ov.rules} rules · ${ov.languages} languages`, 'alert')}
        ${statTile('Tickets', ov.tickets, `${ov.open_tickets} open`, 'ticket', ov.open_tickets ? 'var(--medium)' : null)}
      </div>
      <div class="grid g-split mt-16">
        <div class="panel">
          <div class="panel-head"><h3>Accounts by role</h3><span class="sub">${users.length} total</span></div>
          <div class="panel-body">
            ${roleBar.map(([label, n, color]) => `
              <div class="bar-row" style="margin-bottom:9px">
                <span style="min-width:78px;text-transform:capitalize">${label}</span>
                <span class="bar-track"><span class="bar-fill" style="display:block;width:${users.length ? Math.round((n / users.length) * 100) : 0}%;background:${color}"></span></span>
                <span class="bar-count">${n}</span>
              </div>`).join('')}
            <div class="sep"></div>
            <div class="row between hint wrap" style="gap:8px">
              <span>${ov.projects} projects · ${ov.reports} reports · ${ov.notifications} notifications</span>
              <span class="mono">engine ${UI.esc(ov.engine_version)}</span>
            </div>
          </div>
        </div>
        <div class="panel">
          <div class="panel-head"><h3>Open tickets</h3><span class="sub">${open.length} active</span></div>
          <div class="panel-body flush">
            ${open.length ? open.slice(0, 5).map(t => `
              <div class="list-row" style="cursor:default">
                <span class="badge" style="flex:none;--sc:${t.status === 'responded' ? 'var(--good)' : 'var(--high)'}">${UI.esc(t.status)}</span>
                <div class="lr-main">
                  <div class="lr-title" style="font-size:12.5px">${UI.esc(t.subject)}</div>
                  <div class="lr-meta">${UI.esc(t.creator_name || t.creator_email)} · ${UI.timeAgo(t.created_at)}</div>
                </div>
              </div>`).join('') : UI.empty('No active tickets')}
          </div>
        </div>
      </div>
      <div class="panel mt-16">
        <div class="panel-head"><h3>Recent activity</h3>
          <button class="btn btn-sm btn-ghost" data-goto="logs" style="margin-left:auto">View all</button></div>
        <div class="panel-body flush">
          ${logs.length ? logs.slice(0, 6).map(l => `
            <div class="list-row" style="cursor:default">
              <span class="badge" style="--sc:var(--accent);flex:none;max-width:150px;overflow:hidden;text-overflow:ellipsis">${UI.esc(l.action)}</span>
              <div class="lr-main">
                <div class="lr-title" style="font-size:12.5px">${UI.esc(l.details)}</div>
                <div class="lr-meta">${UI.esc(l.actor_email || 'system')} · ${UI.timeAgo(l.created_at)}</div>
              </div>
            </div>`).join('') : UI.empty('No activity recorded yet')}
        </div>
      </div>`;
    body.querySelectorAll('[data-goto]').forEach(b => b.addEventListener('click', () =>
      document.querySelector(`#admin-tabs .tab[data-tab="${b.dataset.goto}"]`)?.click()));
  }

  /* admin console — all reports generated across users */
  async function adminReports(body) {
    const rows = await AegisAPI.adminReports();
    body.innerHTML = `<div class="panel"><div class="panel-head"><h3>Generated reports</h3>
      <span class="sub">${rows.length} across all users</span></div>
      <div class="panel-body flush">
        ${rows.length ? rows.map(r => `
          <div class="list-row" style="cursor:default">
            <span class="badge" style="--sc:var(--accent);flex:none;text-transform:uppercase">${UI.esc(r.format)}</span>
            <div class="lr-main">
              <div class="lr-title">${UI.esc(r.title || 'Scan report')}</div>
              <div class="lr-meta">${UI.esc(r.user_name)} · ${UI.esc(r.user_email)} · ${UI.timeAgo(r.created_at)}</div>
            </div>
            <button class="btn btn-sm" data-viewrep="${r.id}" data-fmt="${UI.esc(r.format)}">View</button>
            <button class="btn btn-sm" data-open-scan="${r.scan_id}">Scan</button>
            <button class="btn btn-sm" data-dl="${r.id}" title="Download">${UI.icon('download', 13)}</button>
          </div>`).join('') : UI.empty('No reports generated yet', 'Reports appear here when users export scan results')}
      </div></div>`;
    body.querySelectorAll('[data-dl]').forEach(btn => btn.addEventListener('click', async () => {
      try { await AegisAPI.downloadReport(btn.dataset.dl); UI.toast('Downloaded', 'ok'); }
      catch (e) { UI.toast(e.message, 'err'); }
    }));
    body.querySelectorAll('[data-viewrep]').forEach(btn => btn.addEventListener('click', () =>
      openReportViewer(btn.dataset.viewrep, btn.dataset.fmt)));
    body.querySelectorAll('[data-open-scan]').forEach(btn =>
      btn.addEventListener('click', () => openScan(btn.dataset.openScan)));
  }

  /* ------------------------------------------------------------------ *
   * developer dashboard — assigned projects, findings, remediation
   * ------------------------------------------------------------------ */
  /* shared wiring for the "open AI configuration support" buttons */
  function wireAiSupportLinks(host) {
    host.querySelectorAll('[data-goto-ai-support]').forEach(el =>
      el.addEventListener('click', () => go('aisupport')));
  }

  async function renderDeveloper(host) {
    const me = AegisAPI.user() || {};
    if (me.role !== 'developer' && me.role !== 'admin' && me.role !== 'super_admin') {
      host.innerHTML = `<div class="view">${UI.empty('Developer role required', 'Your role is ' + (me.role || 'unknown'))}</div>`;
      return;
    }
    let devReq = null;
    try { devReq = await AegisAPI.developerRequest(); } catch { devReq = null; }
    if (devReq?.status === 'suspended') {
      host.innerHTML = `<div class="view"><div class="panel"><div class="panel-body">
        <h3>⛔ Developer access suspended</h3>
        <p>Your developer access has been temporarily suspended.${devReq.note ? ` Reason: ${UI.esc(devReq.note)}` : ''}</p>
        <p class="hint">Your normal account features (own projects, scans and AI configuration) still work.
        Developer tools unlock again when a Super Admin reactivates your access.</p>
      </div></div></div>`;
      return;
    }
    const [projects, scans, tickets] = await Promise.all([
      AegisAPI.projects(), AegisAPI.scans(30), AegisAPI.tickets(),
    ]);
    // BYOK: configuration support requests escalated to this developer.
    // Sanitized diagnostics only — a user's API key is never returned.
    const aiSupport = await AegisAPI.developerAiSupport()
      .catch(() => ({ tickets: [], counts: {} }));
    // Human review queue: verification requests assigned to THIS developer.
    const reviewQueue = await AegisAPI.reviewQueue()
      .catch(() => ({ reviews: [], counts: {} }));
    const myReviews = (reviewQueue.reviews || []).filter(r => r.is_open);
    const assignedIds = new Set(projects.filter(p => p.assigned_to_id === me.id).map(p => p.id));
    const assignedScans = scans.filter(s => assignedIds.has(s.project_id));
    const details = await Promise.all(
      assignedScans.slice(0, 8).map(s => AegisAPI.scan(s.id).catch(() => null)));
    const findings = [];
    details.filter(Boolean).forEach(s => s.findings.forEach(f => {
      if (f.status === 'open') findings.push({ ...f, scanId: s.id, scanTarget: s.target });
    }));
    const order = { critical: 0, high: 1, medium: 2, low: 3, info: 4 };
    findings.sort((a, b) => order[a.severity] - order[b.severity]);
    const severe = findings.filter(f => f.severity === 'critical' || f.severity === 'high');
    const openTickets = tickets.filter(t => t.status !== 'closed');
    const fixLine = (f) => String(f.fix_hint || '').split('\n')[0].slice(0, 130);

    const devApprovedCard = devReq?.status === 'approved'
      ? `<div class="panel" style="margin-bottom:16px"><div class="panel-body">
           <b>✔ Developer access approved</b>
           <div class="hint">Your developer access has been approved. Your active permissions:
             ${(devReq.effective_permissions || []).map(p => `<span class="chip">${UI.esc(p)}</span>`).join(' ') || 'none yet — ask a Super Admin to assign permissions'}</div>
         </div></div>`
      : '';
    host.innerHTML = `<div class="view">
      ${devApprovedCard}
      <div class="grid g-4">
        ${statTile('Assigned projects', assignedIds.size, 'yours to review', 'folder')}
        ${statTile('Critical & high', severe.length, 'open · fix first', 'alert', severe.length ? 'var(--critical)' : 'var(--good)')}
        ${statTile('Open findings', findings.length, 'across assignments', 'chart')}
        ${statTile('Assigned tickets', openTickets.length, 'forwarded to you', 'ticket', openTickets.length ? 'var(--medium)' : null)}
        ${statTile('Reviews to verify', myReviews.length, 'assigned to you', 'shield', myReviews.length ? 'var(--accent)' : null)}
      </div>

      <div class="panel mt-16">
        <div class="panel-head">
          <h3>${UI.icon('shield', 15)} Human reviews awaiting your verification</h3>
          <span class="sub">${reviewQueue.counts?.open ?? 0} open · ${reviewQueue.counts?.total ?? 0} assigned to you</span>
        </div>
        <div class="panel-body">
          <div class="hint" style="margin-bottom:10px">
            These users asked a real developer to check their scan findings. Verdicts are
            recorded under your name — the platform never labels anything
            “verified” without a developer assessment.
          </div>
          <div class="panel-body flush" style="margin:0 -16px">
            ${myReviews.length ? myReviews.slice(0, 5).map(r => reviewCard(r)).join('')
              : UI.empty('No reviews assigned to you', 'Administrators route new requests to you here')}
          </div>
          <div class="row mt-16"><button class="btn btn-ghost btn-sm" data-goto-reviews>
            ${UI.icon('shield', 13)} Open review queue</button></div>
        </div>
      </div>

      <div class="panel mt-16">
        <div class="panel-head">
          <h3>${UI.icon('plug', 15)} AI configuration assistance</h3>
          <span class="sub">${aiSupport.counts?.open ?? 0} open · ${aiSupport.counts?.total ?? 0} assigned to you</span>
        </div>
        <div class="panel-body">
          <div class="hint" style="margin-bottom:10px">
            Help users connect their own AI provider. You see their selected provider, model,
            configuration status, error category and sanitized connection-test history —
            <strong>never their API key</strong>, which no endpoint can return.
          </div>
          ${(aiSupport.tickets || []).length ? `
          <div class="panel-body flush" style="margin:0 -16px">
            ${aiSupport.tickets.slice(0, 5).map(t => `
              <div class="list-row" data-goto-ai-support style="cursor:pointer;align-items:flex-start">
                <span class="badge" style="flex:none;--sc:${t.status === 'closed' ? 'var(--text-mute)' : 'var(--high)'}">${UI.esc(t.status)}</span>
                <div class="lr-main">
                  <div class="lr-title">${UI.esc(t.subject)}</div>
                  <div class="lr-meta">${UI.esc(t.creator_email || '—')} ·
                    ${UI.esc(t.category_label || t.category)}${t.provider ? ' · ' + UI.esc(t.provider) : ''}
                    ${t.error_category ? ' · ' + UI.esc(t.error_category) : ''}</div>
                </div>
                <span class="chev">${UI.icon('chev', 14)}</span>
              </div>`).join('')}
          </div>` : UI.empty('No configuration requests assigned to you',
              'Support escalates AI provider problems here')}
          <div class="row mt-16"><button class="btn btn-ghost btn-sm" data-goto-ai-support>
            ${UI.icon('plug', 13)} Open AI configuration support</button></div>
        </div>
      </div>

      <div class="grid g-split mt-16">
        <div class="panel">
          <div class="panel-head"><h3>${UI.icon('folder', 15)} Projects</h3>
            <span class="sub">${assignedIds.size} assigned · ${projects.length - assignedIds.size} owned by you</span></div>
          <div class="panel-body flush">
            ${projects.length ? projects.map(p => `
              <div class="list-row" data-project="${p.id}" style="cursor:${assignedIds.has(p.id) ? 'pointer' : 'default'}">
                <div class="avatar">${UI.esc(p.name.slice(0, 2).toUpperCase())}</div>
                <div class="lr-main">
                  <div class="lr-title">${UI.esc(p.name)}${assignedIds.has(p.id) ? ' <span class="badge" style="--sc:var(--accent)">assigned to you</span>' : ''}</div>
                  <div class="lr-meta">${p.scan_count} scans · ${p.open_findings} open findings${p.assigned_to_name && !assignedIds.has(p.id) ? ' · ' + UI.esc(p.assigned_to_name) : ''}</div>
                </div>
                ${p.latest_score != null ? UI.scoreChip(p.latest_score, p.latest_grade) : '<span class="hint">no scans</span>'}
              </div>`).join('') : UI.empty('No projects yet', 'An admin assigns projects to your account')}
          </div>
        </div>
        <div class="panel">
          <div class="panel-head"><h3>${UI.icon('ticket', 15)} Assigned tickets</h3>
            <span class="sub">${openTickets.length} open</span></div>
          <div class="panel-body flush" id="dev-tickets">
            ${tickets.length ? tickets.slice(0, 6).map(t => `
              <div class="list-row" data-dev-ticket style="cursor:pointer;align-items:flex-start">
                <span class="badge" style="flex:none;--sc:${t.status === 'closed' ? 'var(--text-mute)' : t.status === 'responded' ? 'var(--good)' : t.status === 'forwarded' ? 'var(--medium)' : 'var(--high)'}">${UI.esc(t.status)}</span>
                <div class="lr-main">
                  <div class="lr-title">${UI.esc(t.subject)}</div>
                  <div class="lr-meta">${UI.esc(t.creator_name || t.creator_email)} · ${UI.timeAgo(t.created_at)}</div>
                </div>
              </div>`).join('') : UI.empty('No assigned tickets', 'Support forwards issues to developers here')}
          </div>
        </div>
      </div>

      <div class="panel mt-16">
        <div class="panel-head"><h3>${UI.icon('alert', 15)} Remediation queue</h3>
          <span class="sub">${findings.length} open finding${findings.length === 1 ? '' : 's'} on assigned projects</span></div>
        <div class="panel-body flush">
          ${findings.length ? findings.slice(0, 20).map(f => `
            <div class="list-row" data-scan="${f.scanId}" style="align-items:flex-start">
              <i class="sev-dot sev-${f.severity}" style="flex:none;margin-top:5px"></i>
              <div class="lr-main">
                <div class="lr-title">${UI.esc(f.title)} ${UI.sevBadge(f.severity)}</div>
                <div class="lr-meta"><span class="mono">${UI.esc(f.file)}:${f.line}</span> · ${UI.esc(f.scanTarget)} · ${UI.esc(f.cwe)}</div>
                <div class="lr-meta" style="color:var(--text-mute)">Fix: ${UI.esc(fixLine(f))}</div>
              </div>
              <span class="chev">${UI.icon('chev', 14)}</span>
            </div>`).join('') : UI.empty('Nothing to remediate', 'Assigned projects have no open findings')}
        </div>
      </div>
    </div>`;

    host.querySelectorAll('[data-scan]').forEach(el =>
      el.addEventListener('click', () => openScan(el.dataset.scan)));
    host.querySelectorAll('[data-project]').forEach(el => {
      if (el.style.cursor === 'pointer') el.addEventListener('click', () => go('projects'));
    });
    host.querySelectorAll('[data-dev-ticket]').forEach(el =>
      el.addEventListener('click', () => go('tickets')));
    host.querySelectorAll('[data-goto-reviews]').forEach(el =>
      el.addEventListener('click', () => go('reviews')));
    wireAiSupportLinks(host);
  }

  /* ------------------------------------------------------------------ *
   * support desk — ticket queue with status tracking
   * ------------------------------------------------------------------ */
  async function renderSupport(host) {
    const me = AegisAPI.user() || {};
    if (me.role !== 'support' && me.role !== 'admin' && me.role !== 'super_admin') {
      host.innerHTML = `<div class="view">${UI.empty('Support role required', 'Your role is ' + (me.role || 'unknown'))}</div>`;
      return;
    }
    const tickets = await AegisAPI.tickets();
    state.tickets = tickets;
    // BYOK: AI/API configuration requests. Sanitized diagnostics only.
    const aiQueue = await AegisAPI.supportAiTickets()
      .catch(() => ({ tickets: [], counts: {} }));
    const aiOpen = (aiQueue.tickets || []).filter(t => t.status !== 'closed').length;
    const counts = { open: 0, responded: 0, forwarded: 0, closed: 0 };
    tickets.forEach(t => { counts[t.status] = (counts[t.status] || 0) + 1; });
    const filter = state.supportFilter || 'active';
    const match = (t) => filter === 'all' ? true
      : filter === 'active' ? t.status !== 'closed'
      : t.status === filter;
    const shown = tickets.filter(match);

    host.innerHTML = `<div class="view">
      <div class="grid g-4">
        ${statTile('Open', counts.open, 'awaiting first response', 'desk', counts.open ? 'var(--high)' : 'var(--good)')}
        ${statTile('Responded', counts.responded, 'answered, not closed', 'ticket', counts.responded ? 'var(--accent)' : null)}
        ${statTile('Forwarded', counts.forwarded, 'with developers', 'code', counts.forwarded ? 'var(--medium)' : null)}
        ${statTile('Closed', counts.closed, 'resolved', 'check', 'var(--good)')}
      </div>

      <div class="panel mt-16">
        <div class="panel-head">
          <h3>${UI.icon('plug', 15)} AI &amp; API configuration requests</h3>
          <span class="sub">${aiOpen} active · ${(aiQueue.tickets || []).length} total</span>
        </div>
        <div class="panel-body">
          <div class="hint" style="margin-bottom:10px">
            Invalid API key reports, provider connection problems, model configuration
            problems, AI review failures and account issues. You can see the requester's
            provider, model, connection status and error category to help them —
            <strong>never their API key</strong>. Escalate to a Developer from the ticket.
          </div>
          ${(aiQueue.tickets || []).length ? `
          <div class="panel-body flush" style="margin:0 -16px">
            ${aiQueue.tickets.slice(0, 6).map(t => `
              <div class="list-row" data-goto-ai-support style="cursor:pointer;align-items:flex-start">
                <span class="badge" style="flex:none;--sc:${t.status === 'closed' ? 'var(--text-mute)' : t.status === 'responded' ? 'var(--good)' : t.status === 'forwarded' ? 'var(--medium)' : 'var(--high)'}">${UI.esc(t.status)}</span>
                <div class="lr-main">
                  <div class="lr-title">${UI.esc(t.subject)}
                    ${t.is_ai_issue ? '<span class="badge" style="--sc:var(--accent)">AI config</span>' : ''}</div>
                  <div class="lr-meta">${UI.esc(t.creator_email || '—')} ·
                    ${UI.esc(t.category_label || t.category)}${t.provider ? ' · ' + UI.esc(t.provider) : ''}
                    ${t.error_category ? ' · ' + UI.esc(t.error_category) : ''}</div>
                </div>
                <span class="chev">${UI.icon('chev', 14)}</span>
              </div>`).join('')}
          </div>` : UI.empty('No configuration tickets yet',
              'Users raise these from AI Provider Configuration → Request configuration help')}
          <div class="row mt-16"><button class="btn btn-ghost btn-sm" data-goto-ai-support>
            ${UI.icon('plug', 13)} Open AI configuration queue</button></div>
        </div>
      </div>

      <div class="panel mt-16">
        <div class="panel-head"><h3>${UI.icon('desk', 15)} Ticket queue</h3>
          <span class="sub">${tickets.length} total · ${counts.open + counts.responded + counts.forwarded} active</span></div>
        <div class="filters">
          <div class="row wrap" style="gap:6px" id="sup-filters">
            ${[['active', 'Active'], ['open', 'Open'], ['responded', 'Responded'], ['forwarded', 'Forwarded'], ['closed', 'Closed'], ['all', 'All']]
              .map(([k, l]) => `<button class="chip ${k === filter ? 'on' : ''}" data-sup="${k}">${l}</button>`).join('')}
          </div>
          <div class="search">${UI.icon('search', 14)}
            <input id="sup-search" placeholder="Search subject or requester…"></div>
        </div>
        <div class="panel-body flush" id="sup-list">
          ${shown.length ? shown.map(t => `
            <div class="list-row" data-ticket="${t.id}" style="align-items:flex-start">
              <span class="badge" style="flex:none;--sc:${t.status === 'closed' ? 'var(--text-mute)' : t.status === 'responded' ? 'var(--good)' : t.status === 'forwarded' ? 'var(--medium)' : 'var(--high)'}">${UI.esc(t.status)}</span>
              <div class="lr-main">
                <div class="lr-title">${UI.esc(t.subject)}</div>
                <div class="lr-meta">${UI.esc(t.creator_name || t.creator_email)} · ${UI.timeAgo(t.created_at)}</div>
              </div>
              <span class="chev">${UI.icon('chev', 14)}</span>
            </div>`).join('') : UI.empty('No tickets in this view', 'Switch the filter above')}
        </div>
      </div>
      <div id="ticket-detail" class="mt-16"></div>
    </div>`;

    host.querySelectorAll('[data-ticket]').forEach(row =>
      row.addEventListener('click', () => openTicket(row.dataset.ticket, host)));
    host.querySelectorAll('[data-sup]').forEach(chip => chip.addEventListener('click', () => {
      state.supportFilter = chip.dataset.sup;
      renderSupport(host);
    }));
    wireAiSupportLinks(host);
    const search = host.querySelector('#sup-search');
    if (search) search.addEventListener('input', () => {
      const q = search.value.toLowerCase();
      host.querySelectorAll('#sup-list .list-row').forEach(row => {
        row.style.display = row.textContent.toLowerCase().includes(q) ? '' : 'none';
      });
    });
  }

  /* ------------------------------------------------------------------ *
   * reports — saved report history and downloads
   * ------------------------------------------------------------------ */
  async function renderReports(host) {
    const reports = await AegisAPI.reports();
    host.innerHTML = `<div class="view">
      <div class="panel">
        <div class="panel-head"><h3>${UI.icon('file', 15)} Report history</h3>
          <span class="sub">${reports.length} generated</span>
          <button class="btn btn-sm btn-ghost" id="rep-refresh" style="margin-left:auto">Refresh</button></div>
        <div class="panel-body flush">
          ${reports.length ? reports.map(r => `
            <div class="list-row" style="cursor:default">
              <span class="badge" style="--sc:var(--accent);flex:none;text-transform:uppercase">${UI.esc(r.format)}</span>
              <div class="lr-main">
                <div class="lr-title">${UI.esc(r.title || 'Scan report')}</div>
                <div class="lr-meta mono" style="font-size:11px">scan ${UI.esc(r.scan_id.slice(0, 10))}… · ${UI.timeAgo(r.created_at)}</div>
              </div>
              <button class="btn btn-sm" data-viewrep="${r.id}" data-fmt="${UI.esc(r.format)}">View</button>
              <button class="btn btn-sm" data-open-scan="${r.scan_id}">Open scan</button>
              <button class="btn btn-sm" data-dl="${r.id}">${UI.icon('download', 13)} Download</button>
            </div>`).join('') : UI.empty('No reports yet', 'Generate one from any scan result — HTML, Markdown, JSON, SARIF or PDF')}
        </div>
      </div>
      <div class="panel mt-16">
        <div class="panel-head"><h3>How reporting works</h3></div>
        <div class="panel-body">
          <div class="prose">Each scan can export <b>HTML, Markdown, JSON, SARIF and PDF</b> from its result page. PDF reports download directly; HTML reports can also be previewed here.
          Saved HTML reports appear here with one-click download; the generating scan stays one click away.
          Reports are stored per user — administrators can review every generated report from the Admin console.</div>
        </div>
      </div>
    </div>`;

    host.querySelector('#rep-refresh').addEventListener('click', () => renderReports(host));
    host.querySelectorAll('[data-dl]').forEach(btn => btn.addEventListener('click', async () => {
      try { await AegisAPI.downloadReport(btn.dataset.dl); UI.toast('Report downloaded', 'ok'); }
      catch (e) { UI.toast(e.message, 'err'); }
    }));
    host.querySelectorAll('[data-viewrep]').forEach(btn => btn.addEventListener('click', () =>
      openReportViewer(btn.dataset.viewrep, btn.dataset.fmt)));
    host.querySelectorAll('[data-open-scan]').forEach(btn =>
      btn.addEventListener('click', () => openScan(btn.dataset.openScan)));
  }

  /* In-browser report preview: HTML renders directly, other formats as text.
     Print goes through the iframe so the browser's "Save as PDF" works. */
  async function openReportViewer(id, format) {
    if ((format || '').toLowerCase() === 'pdf') {
      const wrap = document.createElement('div');
      wrap.className = 'modal-overlay report-overlay';
      wrap.innerHTML = `<div class="modal report-modal" role="dialog" aria-label="PDF report">
        <div class="report-bar"><b>PDF report</b>
          <div class="report-actions">
            <button type="button" class="btn btn-sm" data-dl>Download PDF</button>
            <button type="button" class="btn btn-sm btn-ghost" data-x>Close</button>
          </div></div>
        <div class="panel-body">PDF reports are downloaded as a file so they can be archived, shared or printed from any PDF reader.</div>
      </div>`;
      document.body.appendChild(wrap);
      const closePdf = () => wrap.remove();
      wrap.addEventListener('click', (e) => { if (e.target === wrap) closePdf(); });
      wrap.querySelector('[data-x]').addEventListener('click', closePdf);
      wrap.querySelector('[data-dl]').addEventListener('click', async () => {
        try { await AegisAPI.downloadReport(id); UI.toast('Report downloaded', 'ok'); }
        catch (e) { UI.toast(e.message, 'err'); }
      });
      return;
    }
    try {
      const { text } = await AegisAPI.fetchReportText(id);
      const isHtml = (format || '').toLowerCase() === 'html' || text.trimStart().startsWith('<!DOCTYPE');
      const srcdoc = isHtml ? text
        : `<pre style="margin:0;padding:24px;font:12.5px/1.7 'JetBrains Mono',monospace;color:#d7dde7;white-space:pre-wrap;word-break:break-word">${UI.esc(text)}</pre>`;
      const wrap = document.createElement('div');
      wrap.className = 'modal-overlay report-overlay';
      wrap.innerHTML = `<div class="modal report-modal" role="dialog" aria-label="Report preview">
        <div class="report-bar">
          <b>${UI.esc(format ? format.toUpperCase() : 'Report')} report</b>
          <div class="report-actions">
            <button type="button" class="btn btn-sm" data-print>Print / Save as PDF</button>
            <button type="button" class="btn btn-sm btn-ghost" data-x>Close</button>
          </div>
        </div>
        <iframe class="report-frame" title="Report preview" sandbox="allow-same-origin"></iframe>
      </div>`;
      document.body.appendChild(wrap);
      const frame = wrap.querySelector('iframe');
      frame.srcdoc = srcdoc;
      const close = () => wrap.remove();
      wrap.addEventListener('click', (e) => { if (e.target === wrap) close(); });
      wrap.querySelector('[data-x]').addEventListener('click', close);
      wrap.querySelector('[data-print]').addEventListener('click', () => {
        try { frame.contentWindow.focus(); frame.contentWindow.print(); }
        catch { UI.toast('Use Download, then open the file to print', 'err'); }
      });
      document.addEventListener('keydown', function onEsc(e) {
        if (e.key === 'Escape') { close(); document.removeEventListener('keydown', onEsc); }
      });
    } catch (e) { UI.toast(e.message, 'err'); }
  }

  /* ------------------------------------------------------------------ *
   * profile (PDF DFD Developer 4.0)
   * ------------------------------------------------------------------ */
  /* ------------------------------------------------------------------ *
   * §17-D/E: guided first-time onboarding
   * ------------------------------------------------------------------ */
  async function renderOnboarding(host) {
    const me = await AegisAPI.me();
    const devReq = await AegisAPI.developerRequest();
    const hasType = devReq.status !== null || me.role !== 'user';
    const totalSteps = hasType ? 3 : 4;
    let step = 1;
    let chosen = devReq.status ? 'developer' : 'user';

    host.innerHTML = `<div class="view onb-wrap">
      <div class="onb-progress" role="progressbar" aria-valuemin="1" aria-valuemax="${totalSteps}" aria-valuenow="1">
        <span class="onb-dot on" data-d="1"></span>${Array.from({length: totalSteps - 1}, (_, i) =>
          `<span class="onb-line" data-l="${i}"></span><span class="onb-dot" data-d="${i + 2}"></span>`).join('')}
        <span class="onb-label" id="onb-label">Step 1 of ${totalSteps}</span>
      </div>
      <div class="panel onb-panel" id="onb-body"></div>
    </div>`;

    const body = host.querySelector('#onb-body');
    const label = host.querySelector('#onb-label');
    const wrap = host.querySelector('.onb-progress');

    function paintProgress() {
      wrap.setAttribute('aria-valuenow', String(step));
      label.textContent = `Step ${step} of ${totalSteps}`;
      wrap.querySelectorAll('.onb-dot').forEach(d =>
        d.classList.toggle('on', Number(d.dataset.d) <= step));
      wrap.querySelectorAll('.onb-line').forEach(l =>
        l.classList.toggle('on', Number(l.dataset.l) + 1 < step));
    }

    function esc(v) { return UI.esc(v ?? ''); }

    function typeStep() {
      body.innerHTML = `
        <h3 class="onb-h">Which describes you?</h3>
        <p class="sub">You can change direction later — support and admin roles are provisioned by staff.</p>
        <div class="type-cards onb-cards">
          <button type="button" class="type-card ${chosen === 'user' ? 'on' : ''}" data-role="user">
            <span class="tc-title">I want to secure my project</span>
            <span class="tc-sub">Upload code, scan it, understand findings, get help.</span>
          </button>
          <button type="button" class="type-card ${chosen === 'developer' ? 'on' : ''}" data-role="developer">
            <span class="tc-title">I want to help review &amp; fix security issues</span>
            <span class="tc-sub">Apply as a Developer — approved by the Super Admin.</span>
          </button>
        </div>
        <div class="onb-actions">
          <button class="btn btn-ghost" id="onb-skip">Skip for now</button>
          <button class="btn btn-primary" id="onb-next">Continue</button>
        </div>`;
      body.querySelectorAll('.type-card').forEach(c => c.addEventListener('click', () => {
        chosen = c.dataset.role;
        body.querySelectorAll('.type-card').forEach(x =>
          x.classList.toggle('on', x.dataset.role === chosen));
      }));
      body.querySelector('#onb-next').addEventListener('click', () => { step = 2; paint(); });
      bindSkip();
    }

    function profileStep() {
      const isDev = chosen === 'developer';
      body.innerHTML = `
        <h3 class="onb-h">${isDev ? 'Your developer profile' : 'Your profile'}</h3>
        <p class="sub">Only your name is required — everything else is optional and can be added later in Settings.</p>
        <div class="grid g-2">
          <div class="field"><label for="onb-display">Display name</label>
            <input id="onb-display" value="${esc(me.display_name)}" maxlength="120"></div>
          <div class="field"><label for="onb-org">Organization <span class="opt">optional</span></label>
            <input id="onb-org" value="${esc(me.organization)}" maxlength="160"></div>
        </div>
        <div class="grid g-2">
          <div class="field"><label for="onb-country">Country <span class="opt">optional</span></label>
            <input id="onb-country" value="${esc(me.country)}" maxlength="80"></div>
          <div class="field"><label for="onb-prof">Role / profession <span class="opt">optional</span></label>
            <input id="onb-prof" value="${esc(me.profession)}" maxlength="120"></div>
        </div>
        ${isDev ? `
        <div class="field"><label for="onb-headline">Professional headline</label>
          <input id="onb-headline" value="${esc(me.headline)}" maxlength="200" placeholder="e.g. Backend security reviewer"></div>
        <div class="field"><label for="onb-skills">Technical skills <span class="opt">comma-separated, only what you have</span></label>
          <input id="onb-skills" value="${esc(me.skills)}" maxlength="1000" placeholder="e.g. Python, threat modelling, secure code review"></div>
        <div class="grid g-2">
          <div class="field"><label for="onb-exp">Experience level</label>
            <select id="onb-exp">
              <option value="">Prefer not to say</option>
              ${['junior','mid','senior','lead','principal'].map(l =>
                `<option value="${l}" ${me.experience_level === l ? 'selected' : ''}>${l[0].toUpperCase() + l.slice(1)}</option>`).join('')}
            </select></div>
          <div class="field"><label for="onb-portfolio">GitHub / portfolio <span class="opt">optional</span></label>
            <input id="onb-portfolio" value="${esc(me.portfolio_url)}" maxlength="300"></div>
        </div>
        <div class="field"><label for="onb-linkedin">LinkedIn <span class="opt">optional</span></label>
          <input id="onb-linkedin" value="${esc(me.linkedin_url)}" maxlength="300"></div>
        <div class="field"><label>Developer permissions I am requesting <span class="opt">optional — a Super Admin confirms the final set</span></label>
          <div id="onb-dev-perms" style="display:grid;grid-template-columns:1fr 1fr;gap:2px 14px">
            <label><input type="checkbox" name="reqperm" value="projects.read"> View assigned projects</label>
            <label><input type="checkbox" name="reqperm" value="projects.manage"> Manage assigned projects</label>
            <label><input type="checkbox" name="reqperm" value="scans.read"> View assigned scans</label>
            <label><input type="checkbox" name="reqperm" value="scans.manage"> Run scans on assigned projects</label>
            <label><input type="checkbox" name="reqperm" value="reports.read"> View reports</label>
            <label><input type="checkbox" name="reqperm" value="tickets.ai_support"> Assigned support requests</label>
            <label><input type="checkbox" name="reqperm" value="ai.diagnostics.read"> AI diagnostics (sanitized)</label>
            <label><input type="checkbox" name="reqperm" value="ai.config.own"> Own AI configuration</label>
            <label><input type="checkbox" name="reqperm" value="reviews.perform"> Review security findings</label>
            <label><input type="checkbox" name="reqperm" value="reviews.request.own"> Request reviews of own scans</label>
          </div></div>` : ''}
        <div class="field"><label for="onb-bio">Short description <span class="opt">optional</span></label>
          <textarea id="onb-bio" maxlength="2000" style="min-height:80px"
            placeholder="${isDev ? 'Tell reviewers what you work on.' : 'A line about you.'}">${esc(me.bio)}</textarea></div>
        <div class="onb-actions">
          <button class="btn btn-ghost" id="onb-back">Back</button>
          <button class="btn btn-ghost" id="onb-skip2">Skip for now</button>
          <button class="btn btn-primary" id="onb-save">Save &amp; continue</button>
        </div>`;
      body.querySelector('#onb-back').addEventListener('click', () => { step = Math.max(1, step - 1); paint(); });
      body.querySelector('#onb-save').addEventListener('click', async () => {
        const btn = body.querySelector('#onb-save');
        btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>';
        try {
          const payload = {
            display_name: body.querySelector('#onb-display').value.trim(),
            organization: body.querySelector('#onb-org').value.trim(),
            country: body.querySelector('#onb-country').value.trim(),
            profession: body.querySelector('#onb-prof').value.trim(),
            bio: body.querySelector('#onb-bio').value.trim(),
          };
          if (isDev) {
            payload.account_type = 'developer';
            payload.headline = body.querySelector('#onb-headline').value.trim();
            payload.skills = body.querySelector('#onb-skills').value.trim();
            payload.experience_level = body.querySelector('#onb-exp').value || null;
            payload.portfolio_url = body.querySelector('#onb-portfolio').value.trim();
            payload.linkedin_url = body.querySelector('#onb-linkedin').value.trim();
            payload.requested_permissions = [...body.querySelectorAll('#onb-dev-perms input[name="reqperm"]:checked')].map(i => i.value);
          }
          const d = await AegisAPI.onboarding(payload);
          AegisAPI.setUser(d);
          step = hasType ? 3 : 4;
          paint();
        } catch (e) {
          UI.toast(e.message || 'Could not save your profile', 'err');
          btn.disabled = false; btn.textContent = 'Save & continue';
        }
      });
      bindSkip(body.querySelector('#onb-skip2'));
    }

    async function doneStep() {
      // legal consent gate (Terms + Privacy): OAuth newcomers and users on
      // an older document version see an explicit, unchecked acceptance
      // step before finishing — never silently pre-accepted.
      let consent = null;
      try { consent = await AegisAPI.consent(); } catch { /* non-blocking */ }
      if (consent && consent.accepted === false) {
        body.innerHTML = `
        <h3 class="onb-h">One thing before you start</h3>
        <div class="onb-intro">
          <p>Before using AegisReview AI, please review our
          <a href="/terms" target="_blank" rel="noopener">Terms of Service</a> and
          <a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a>
          (they open in a new tab).</p>
        </div>
        <div class="field">
          <label class="check-line" for="onb-consent">
            <input id="onb-consent" type="checkbox">
            <span>I have read and agree to the <a href="/terms" target="_blank" rel="noopener">Terms of Service</a> and <a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a>.</span>
          </label>
        </div>
        <div class="onb-actions">
          <button class="btn btn-primary" id="onb-agree" disabled>Agree &amp; continue</button>
        </div>`;
        const cb = body.querySelector('#onb-consent');
        const agree = body.querySelector('#onb-agree');
        cb.addEventListener('change', () => { agree.disabled = !cb.checked; });
        agree.addEventListener('click', async () => {
          agree.disabled = true; agree.innerHTML = '<span class="spinner"></span>';
          try { await AegisAPI.acceptConsent(); } catch (e) {
            UI.toast(e.message || 'Could not record consent', 'err');
          }
          paintDone();
        });
        return;
      }
      paintDone();
    }

    function paintDone() {
      const status = (AegisAPI.user() || {}).developer_request_status;
      const isDevApp = status !== null;
      body.innerHTML = `
        <h3 class="onb-h">You're set${isDevApp ? ' — application submitted' : ''}!</h3>
        ${isDevApp ? `
        <div class="onb-status status-pending">⏳ <b>Pending approval.</b> The Super Admin reviews developer applications.
        Until approval your account works as a normal User — scan your own projects right away.</div>
        ` : ''}
        <div class="onb-intro">
          <div class="onb-step"><b>1.</b> Create a project for your codebase.</div>
          <div class="onb-step"><b>2.</b> Upload a ZIP or paste a file into <b>New scan</b>.</div>
          <div class="onb-step"><b>3.</b> Read the findings — every one explains the why and the fix.</div>
          <div class="onb-step"><b>4.</b> Export a report or ask for a developer review when you need one.</div>
        </div>
        <div class="onb-actions">
          <button class="btn btn-primary" id="onb-go">Go to your dashboard</button>
        </div>`;
      body.querySelector('#onb-go').addEventListener('click', async () => {
        try { localStorage.setItem('aegis.welcomed', '1'); } catch { /* private mode */ }
        go(homeView(roleOf()));
      });
    }

    function bindSkip(btn) {
      const b = btn || body.querySelector('#onb-skip');
      if (b) b.addEventListener('click', async () => {
        try { await AegisAPI.onboardingComplete(); } catch { /* non-blocking */ }
        try { localStorage.setItem('aegis.welcomed', '1'); } catch { /* private mode */ }
        go(homeView(roleOf()));
      });
    }

    function paint() {
      paintProgress();
      if (step === 1 && !hasType) typeStep();
      else if (step <= 2) profileStep();
      else doneStep();
    }
    paint();
  }

  async function renderProfile(host) {
    /* §17-G Account settings: profile, security, connected accounts,
       deletion request. Ordinary fields only — role/permissions are
       server-owned and structurally absent from the API payloads. */
    const me = await AegisAPI.me();
    const [identities, devReq, providers] = await Promise.all([
      AegisAPI.identities(), AegisAPI.developerRequest(), AegisAPI.oauthProviders(),
    ]);
    const devStatus = me.developer_request_status;
    const statusCopy = {
      pending: ['Pending approval', 'onb-pending'],
      approved: ['Approved developer', 'onb-approved'],
      rejected: ['Rejected — you may resubmit', 'onb-rejected'],
      suspended: ['Suspended \u2014 developer access paused', 'onb-info'],
      revoked: ['Revoked \u2014 you may re-apply', 'onb-rejected'],
      info_required: ['Additional information required', 'onb-info'],
    }[devStatus];
    const canResubmit = devReq.can_resubmit;

    const linked = identities.map(i => `
      <div class="row between ident-row" data-provider="${UI.esc(i.provider)}">
        <span>${UI.esc(i.provider.charAt(0).toUpperCase() + i.provider.slice(1))} <span class="hint">linked ${i.linked_at ? new Date(i.linked_at).toLocaleDateString() : ''}</span></span>
        <button class="btn btn-ghost ident-unlink" data-provider="${UI.esc(i.provider)}"
          ${me.has_password ? '' : 'disabled title="Set a password first — this is your only login method"'}>Disconnect</button>
      </div>`).join('') || '<div class="hint">No connected accounts yet.</div>';
    const connectBtns = ['google', 'github'].map(p =>
      providers[p] ? `<button class="btn btn-ghost ident-connect" data-provider="${p}">Connect ${p[0].toUpperCase() + p.slice(1)}</button>` : ''
    ).join('');

    host.innerHTML = `<div class="view">
      <div class="grid g-split">
        <div class="panel">
          <div class="panel-head"><h3>${UI.icon('lock', 15)} Profile</h3></div>
          <div class="panel-body">
            <div class="avatar-row">
              <div class="avatar-preview" id="avatar-preview">${me.avatar ? `<img src="${UI.esc(me.avatar)}" alt="avatar">` : UI.esc((me.full_name || 'U').slice(0, 1).toUpperCase())}</div>
              <div class="field" style="flex:1">
                <label for="pr-avatar">Profile picture <span class="opt">optional, ≤256 KB image</span></label>
                <input id="pr-avatar" type="file" accept="image/png,image/jpeg,image/gif,image/webp">
              </div>
            </div>
            <div class="grid g-2">
              <div class="field"><label for="pr-name">Full name</label>
                <input id="pr-name" value="${UI.esc(me.full_name)}" maxlength="120"></div>
              <div class="field"><label for="pr-display">Display name</label>
                <input id="pr-display" value="${UI.esc(me.display_name || '')}" maxlength="120"></div>
            </div>
            <div class="grid g-2 mt-16">
              <div class="field"><label>Email</label>
                <input value="${UI.esc(me.email)}" disabled></div>
              <div class="field"><label>Account type</label>
                <input id="account-type-box" value="${UI.esc(me.role)}${statusCopy ? ' — ' + statusCopy[0] : ''}" disabled></div>
            </div>
            <div class="grid g-2 mt-16">
              <div class="field"><label for="pr-org">Organization <span class="opt">optional</span></label>
                <input id="pr-org" value="${UI.esc(me.organization || '')}" maxlength="160"></div>
              <div class="field"><label for="pr-country">Country <span class="opt">optional</span></label>
                <input id="pr-country" value="${UI.esc(me.country || '')}" maxlength="80"></div>
            </div>
            <div class="field mt-16"><label for="pr-profession">Role / profession <span class="opt">optional</span></label>
              <input id="pr-profession" value="${UI.esc(me.profession || '')}" maxlength="120"></div>
            ${me.role === 'user' || me.role === 'developer' ? `
            <div class="field mt-16"><label for="pr-headline">Professional headline <span class="opt">developer profile</span></label>
              <input id="pr-headline" value="${UI.esc(me.headline || '')}" maxlength="200"></div>
            <div class="grid g-2 mt-16">
              <div class="field"><label for="pr-skills">Technical skills <span class="opt">comma-separated</span></label>
                <input id="pr-skills" value="${UI.esc(me.skills || '')}" maxlength="1000"></div>
              <div class="field"><label for="pr-exp">Experience level</label>
                <select id="pr-exp">
                  <option value="">Prefer not to say</option>
                  ${['junior','mid','senior','lead','principal'].map(l =>
                    `<option value="${l}" ${me.experience_level === l ? 'selected' : ''}>${l[0].toUpperCase() + l.slice(1)}</option>`).join('')}
                </select></div>
            </div>
            <div class="grid g-2 mt-16">
              <div class="field"><label for="pr-portfolio">GitHub / portfolio</label>
                <input id="pr-portfolio" value="${UI.esc(me.portfolio_url || '')}" maxlength="300"></div>
              <div class="field"><label for="pr-linkedin">LinkedIn</label>
                <input id="pr-linkedin" value="${UI.esc(me.linkedin_url || '')}" maxlength="300"></div>
            </div>
            <div class="field mt-16" id="pr-dev-perms">
              <label>Developer permissions I am requesting <span class="opt">optional</span></label>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:2px 14px">
                  <label><input type="checkbox" name="reqperm" value="projects.read" ${((devReq.requested_permissions || []).includes('projects.read')) ? 'checked' : ''}> View assigned projects</label>
                  <label><input type="checkbox" name="reqperm" value="projects.manage" ${((devReq.requested_permissions || []).includes('projects.manage')) ? 'checked' : ''}> Manage assigned projects</label>
                  <label><input type="checkbox" name="reqperm" value="scans.read" ${((devReq.requested_permissions || []).includes('scans.read')) ? 'checked' : ''}> View assigned scans</label>
                  <label><input type="checkbox" name="reqperm" value="scans.manage" ${((devReq.requested_permissions || []).includes('scans.manage')) ? 'checked' : ''}> Run scans on assigned projects</label>
                  <label><input type="checkbox" name="reqperm" value="reports.read" ${((devReq.requested_permissions || []).includes('reports.read')) ? 'checked' : ''}> View reports</label>
                  <label><input type="checkbox" name="reqperm" value="tickets.ai_support" ${((devReq.requested_permissions || []).includes('tickets.ai_support')) ? 'checked' : ''}> Assigned support requests</label>
                  <label><input type="checkbox" name="reqperm" value="ai.diagnostics.read" ${((devReq.requested_permissions || []).includes('ai.diagnostics.read')) ? 'checked' : ''}> AI diagnostics (sanitized)</label>
                  <label><input type="checkbox" name="reqperm" value="ai.config.own" ${((devReq.requested_permissions || []).includes('ai.config.own')) ? 'checked' : ''}> Own AI configuration</label>
                  <label><input type="checkbox" name="reqperm" value="reviews.perform" ${((devReq.requested_permissions || []).includes('reviews.perform')) ? 'checked' : ''}> Review security findings</label>
                  <label><input type="checkbox" name="reqperm" value="reviews.request.own" ${((devReq.requested_permissions || []).includes('reviews.request.own')) ? 'checked' : ''}> Request reviews of own scans</label>
              </div>
            </div>` : ''}
            <div class="field mt-16"><label for="pr-bio">Short description</label>
              <textarea id="pr-bio" style="min-height:90px" maxlength="1000"
                placeholder="A short line about you…">${UI.esc(me.bio || '')}</textarea></div>
            <div class="btn-row mt-16">
              <button class="btn btn-primary" id="pr-save">Save profile</button>
              <button class="btn btn-ghost" id="pr-replay-onboarding">Replay intro</button>
              ${canResubmit ? '<button class="btn btn-ghost" id="pr-resubmit">Resubmit developer application</button>' : ''}
            </div>
          </div>
        </div>
        <div style="display:grid;gap:16px;align-self:start">
          <div class="panel">
            <div class="panel-head"><h3>Account</h3></div>
            <div class="panel-body">
              <div class="prose">
                <div class="row between" style="padding:6px 0"><span>Member since</span><b>${new Date(me.created_at).toLocaleDateString()}</b></div>
                <div class="row between" style="padding:6px 0"><span>Status</span><b>${me.is_active ? 'Active' : 'Disabled'}</b></div>
                <div class="row between" style="padding:6px 0"><span>Email verified</span><b>${me.email_verified === false ? 'No' : 'Yes'}</b></div>
                <div class="row between" style="padding:6px 0"><span>Account type</span><b>${UI.esc(me.role)}</b></div>
                ${statusCopy ? `<div class="row between" style="padding:6px 0"><span>Developer application</span><b class="dev-status-pill ${statusCopy[1]}">${statusCopy[0]}</b></div>` : ''}
              </div>
              <div class="sep"></div>
              <div class="hint">Roles are assigned by administrators and cannot be changed from here. Need a different role? Raise a support ticket.</div>
            </div>
          </div>
          <div class="panel">
            <div class="panel-head"><h3>Security</h3></div>
            <div class="panel-body">
              ${me.has_password ? `
              <div class="field"><label for="pw-current">Current password</label>
                <input id="pw-current" type="password" autocomplete="current-password"></div>
              <div class="field mt-16"><label for="pw-new">New password <span class="opt">≥8 characters</span></label>
                <input id="pw-new" type="password" autocomplete="new-password" minlength="8"></div>
              <button class="btn btn-primary mt-16" id="pw-save" style="width:100%">Change password</button>
              <div class="hint mt-16">Changing your password signs out every other session.</div>` : `
              <div class="hint">This account signs in with a connected provider${me.has_password === false ? ' and has no password set' : ''}. Use the forgot-password flow to set one if you ever lose provider access.</div>`}
              <div class="sep"></div>
              <button class="btn btn-ghost" id="logout-all" style="width:100%">Sign out everywhere</button>
            </div>
          </div>
          <div class="panel">
            <div class="panel-head"><h3>Connected accounts</h3></div>
            <div class="panel-body">
              ${linked}
              <div class="sep"></div>
              <div class="btn-row">${connectBtns || '<span class="hint">Configure Google/GitHub sign-in to enable connecting.</span>'}</div>
            </div>
          </div>
          <div class="panel danger-zone">
            <div class="panel-head"><h3>Danger zone</h3></div>
            <div class="panel-body">
              <div class="hint">Account deletion is handled by an admin after a data/retention review — it is never an instant wipe.</div>
              <button class="btn btn-ghost" id="delete-request" style="width:100%;margin-top:8px">Request account deletion</button>
            </div>
          </div>
        </div>
      </div>
    </div>`;

    /* avatar: file → data URL (size-capped client-side too) */
    const avInput = host.querySelector('#pr-avatar');
    avInput.addEventListener('change', () => {
      const f = avInput.files && avInput.files[0];
      if (!f) return;
      if (f.size > 256 * 1024) { UI.toast('Image must be under 256 KB', 'err'); avInput.value = ''; return; }
      const rd = new FileReader();
      rd.onload = () => {
        const url = String(rd.result);
        host.querySelector('#avatar-preview').innerHTML = `<img src="${UI.esc(url)}" alt="avatar">`;
        avInput.dataset.dataurl = url;
      };
      rd.readAsDataURL(f);
    });

    host.querySelector('#pr-save').addEventListener('click', async () => {
      const btn = host.querySelector('#pr-save');
      btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>';
      try {
        const payload = {
          full_name: host.querySelector('#pr-name').value.trim(),
          display_name: host.querySelector('#pr-display').value.trim(),
          organization: host.querySelector('#pr-org').value.trim(),
          country: host.querySelector('#pr-country').value.trim(),
          profession: host.querySelector('#pr-profession').value.trim(),
          bio: host.querySelector('#pr-bio').value.trim(),
        };
        if (host.querySelector('#pr-headline')) {
          payload.headline = host.querySelector('#pr-headline').value.trim();
          payload.skills = host.querySelector('#pr-skills').value.trim();
          payload.experience_level = host.querySelector('#pr-exp').value || null;
          payload.portfolio_url = host.querySelector('#pr-portfolio').value.trim();
          payload.linkedin_url = host.querySelector('#pr-linkedin').value.trim();
        }
        if (avInput.dataset.dataurl) payload.avatar = avInput.dataset.dataurl;
        const d = await AegisAPI.updateProfile(payload);
        AegisAPI.setUser(d);
        UI.toast('Profile saved', 'ok');
        const u = AegisAPI.user();
        if (u) {
          document.getElementById('user-name').textContent = u.full_name;
          const av = document.getElementById('user-avatar');
          if (u.avatar) av.innerHTML = `<img src="${UI.esc(u.avatar)}" alt="" style="width:100%;height:100%;object-fit:cover;border-radius:50%">`;
          else av.textContent = (u.full_name || 'U').slice(0, 1).toUpperCase();
        }
      } catch (e) { UI.toast(e.message, 'err'); }
      btn.disabled = false; btn.textContent = 'Save profile';
    });

    host.querySelector('#pr-replay-onboarding').addEventListener('click', () => go('onboarding'));

    const resub = host.querySelector('#pr-resubmit');
    if (resub) resub.addEventListener('click', async () => {
      try {
        const chosen = [...host.querySelectorAll('#pr-dev-perms input[name="reqperm"]:checked')].map(i => i.value);
        if (devReq.status === 'revoked') {
          await AegisAPI.createDeveloperRequest({
            headline: host.querySelector('#pr-headline')?.value.trim() || '',
            requested_permissions: chosen,
          });
          UI.toast('Application submitted \u2014 pending Super Admin approval', 'ok');
        } else {
          const r = await AegisAPI.resubmitDeveloperRequest();
          UI.toast(r.detail || 'Application resubmitted', 'ok');
        }
        renderProfile(host);
      } catch (e) { UI.toast(e.message, 'err'); }
    });

    const pwSave = host.querySelector('#pw-save');
    if (pwSave) pwSave.addEventListener('click', async () => {
      const cur = host.querySelector('#pw-current').value;
      const nw = host.querySelector('#pw-new').value;
      if (!cur) { UI.toast('Enter your current password', 'err'); return; }
      if (nw.length < 8) { UI.toast('New password must be at least 8 characters', 'err'); return; }
      try {
        const r = await AegisAPI.changePassword(cur, nw);
        UI.toast(r.detail || 'Password updated', 'ok');
        AegisAPI.logout();
        showAuth('login', 'Password changed — sign in with your new password.');
      } catch (e) { UI.toast(e.message, 'err'); }
    });

    host.querySelector('#logout-all').addEventListener('click', async () => {
      try {
        await AegisAPI.logoutAll();
      } catch { /* session may already be dead */ }
      AegisAPI.logout();
      showAuth('login', 'Signed out everywhere. Sign in again to continue.');
    });

    host.querySelectorAll('.ident-unlink').forEach(btn => btn.addEventListener('click', async () => {
      if (btn.disabled) return;
      try {
        const r = await AegisAPI.unlinkIdentity(btn.dataset.provider);
        UI.toast(r.detail || 'Disconnected', 'ok');
        renderProfile(host);
      } catch (e) { UI.toast(e.message, 'err'); }
    }));
    host.querySelectorAll('.ident-connect').forEach(btn => btn.addEventListener('click', () => {
      /* the OAuth start endpoint links the provider to the signed-in account */
      window.location.href = `/api/auth/oauth/${btn.dataset.provider}`;
    }));

    host.querySelector('#delete-request').addEventListener('click', async () => {
      try {
        const r = await AegisAPI.requestAccountDeletion();
        UI.toast(r.detail || 'Deletion request submitted', 'ok');
      } catch (e) { UI.toast(e.message, 'err'); }
    });
  }

  /* ------------------------------------------------------------------ *
   * rules
   * ------------------------------------------------------------------ */
  async function renderRules(host) {
    const rules = state.rules || (state.rules = await AegisAPI.rules());
    const counts = UI.SEV.reduce((a, s) => (a[s] = rules.filter(r => r.severity === s).length, a), {});

    host.innerHTML = `<div class="view">
      <div class="grid g-4" style="margin-bottom:16px">
        ${UI.SEV.slice(0, 4).map(s => statTile(s, counts[s], 'rules', 'shield', `var(--${s})`)).join('')}
      </div>
      <div class="panel">
        <div class="panel-head"><h3>${UI.icon('code', 15)} ${rules.length} rules</h3>
          <div class="search" style="margin-left:auto;max-width:260px">${UI.icon('search', 14)}
            <input id="r-search" placeholder="Search rules, CWE, OWASP…"></div></div>
        <div class="panel-body flush" id="rule-list">
          ${rules.map(r => `
            <div class="finding" data-rule>
              <div class="finding-head">
                <span class="chev">${UI.icon('chev', 14)}</span>
                <div class="fh-main">
                  <div class="fh-title">${UI.esc(r.title)} ${UI.sevBadge(r.severity)}</div>
                  <div class="fh-meta">
                    <span class="mono">${UI.esc(r.id)}</span>
                    <span>${UI.esc(r.cwe)}</span>
                    <span class="hint">${UI.esc(r.owasp)}</span>
                  </div>
                </div>
              </div>
              <div class="finding-body">
                <div class="section-label">Why it matters</div>
                <div class="prose">${UI.rich(r.why)}</div>
                <div class="section-label">Fix</div>
                <div class="prose">${UI.rich(r.fix_hint)}</div>
                <div class="row wrap mt-16" style="gap:6px">
                  ${r.languages.slice(0, 8).map(l => `<span class="chip" style="cursor:default">${UI.esc(l)}</span>`).join('')}
                  ${r.tags.map(t => `<span class="chip" style="cursor:default;color:var(--text-mute)">#${UI.esc(t)}</span>`).join('')}
                </div>
              </div>
            </div>`).join('')}
        </div>
      </div>
    </div>`;

    host.querySelectorAll('.finding-head').forEach(h => h.addEventListener('click', () =>
      h.parentElement.classList.toggle('open')));
    host.querySelector('#r-search').addEventListener('input', (e) => {
      const q = e.target.value.toLowerCase();
      host.querySelectorAll('[data-rule]').forEach(el => {
        el.style.display = el.textContent.toLowerCase().includes(q) ? '' : 'none';
      });
    });
  }

  /* ------------------------------------------------------------------ *
   * API docs
   * ------------------------------------------------------------------ */
  async function renderApiKeys(host) {
    host.innerHTML = `<div class="view">${UI.skeletonRows(4)}</div>`;
    let keys = null, usage = null;
    try { keys = await AegisAPI.apiKeys(); } catch (e) { /* error state below */ }
    try { usage = await AegisAPI.apiUsage(); } catch (e) { /* usage is optional */ }
    const active = keys ? keys.filter(k => !k.revoked).length : 0;
    const totalReq = usage ? usage.total_requests : (keys || []).reduce((a, k) => a + (k.usage_count || 0), 0);
    const hourly = usage ? usage.hourly_limit_per_key : 100;
    const fmtDate = (d) => d ? new Date(d).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' }) : '—';
    const rows = keys === null
      ? `<div class="empty">Could not load your API keys. Check your connection and try again.</div>`
      : keys.length === 0
        ? `<div class="empty">No API keys yet — generate one to start calling the v1 API.</div>`
        : keys.map(k => `
          <div class="list-row">
            <div class="lr-main">
              <div class="lr-title">${UI.esc(k.name)} <span class="mono dim">${UI.esc(k.key_prefix)}…</span></div>
              <div class="lr-meta">Created ${fmtDate(k.created_at)} · ${k.usage_count || 0} requests · Last used ${k.last_used_at ? UI.timeAgo(k.last_used_at) : 'never'}</div>
            </div>
            ${k.revoked
              ? '<span class="badge">Revoked</span>'
              : `<button class="btn btn-danger btn-sm" data-revoke="${k.id}">Revoke</button>`}
          </div>`).join('');
    const recent = (usage && usage.recent) || [];
    const recentHtml = recent.length ? `<div class="section-label mt-16">Recent requests</div>` + recent.map(r => `
          <div class="list-row">
            <div class="lr-main">
              <div class="lr-title"><span class="mono">${UI.esc(r.action)}</span> <span class="dim">${UI.esc(r.path)}</span></div>
              <div class="lr-meta">${r.key_prefix ? UI.esc(r.key_prefix) + '… · ' : ''}${UI.timeAgo(r.created_at)}</div>
            </div>
            <span class="badge">${r.status_code}</span>
          </div>`).join('') : '';
    host.innerHTML = `<div class="view">
      <div class="panel">
        <div class="panel-head"><h3>${icon('key', 15)} API keys</h3>
          <span class="badge">${active} active</span></div>
        <div class="panel-body">
          <p class="muted">Keys authenticate the versioned REST API (<span class="mono">${UI.esc(location.origin)}/api/v1</span>). The secret is shown once when created — only its hash is stored. Revoke any key instantly.</p>
          <div class="field mt-8"><label for="new-key-name">Key name</label>
            <input id="new-key-name" class="input-mono" type="text" maxlength="120" placeholder="e.g. CI pipeline">
          </div>
          <div class="row mt-8">
            <button class="btn btn-primary btn-sm" id="create-key-btn">${icon('key', 13)} Generate key</button>
            <a class="btn btn-ghost btn-sm" href="/api" target="_blank" rel="noopener">API overview</a>
            <a class="btn btn-ghost btn-sm" href="/docs" target="_blank" rel="noopener">API reference</a>
          </div>
          <div id="key-secret-slot"></div>
        </div>
      </div>
      <div class="panel mt-16">
        <div class="panel-head"><h3>${icon('grid', 15)} Usage</h3>
          <span class="badge">${totalReq} total requests</span></div>
        <div class="panel-body">
          <p class="muted">Scan creation is limited to ${hourly} requests/hour per credential. Status, findings, and report reads are not counted.</p>
          ${rows}
          ${recentHtml}
        </div>
      </div>
    </div>`;
    host.querySelectorAll('[data-revoke]').forEach(btn => {
      btn.addEventListener('click', async () => {
        if (!confirm('Revoke this API key? Applications using it will be rejected immediately.')) return;
        try {
          await AegisAPI.revokeApiKey(btn.dataset.revoke);
          UI.toast('API key revoked', 'ok');
          renderApiKeys(host);
        } catch (e) { UI.toast('Could not revoke key', 'err'); }
      });
    });
    const createBtn = host.querySelector('#create-key-btn');
    createBtn.addEventListener('click', async () => {
      const name = host.querySelector('#new-key-name').value.trim() || 'API key';
      createBtn.disabled = true;
      try {
        const created = await AegisAPI.createApiKey(name);
        const secret = created.api_key;
        UI.toast('API key created — copy it now, it will not be shown again', 'ok');
        await renderApiKeys(host);
        const slot = host.querySelector('#key-secret-slot');
        if (slot) {
          slot.innerHTML = `<div class="panel mt-16">
            <div class="panel-head"><h3>${icon('key', 15)} New API key — copy it now</h3></div>
            <div class="panel-body">
              <p class="muted">This secret is shown only once. Store it in your server-side secret storage.</p>
              <div class="code-block" style="max-height:none;padding:12px"><pre style="margin:0;white-space:pre-wrap;word-break:break-all;font-family:var(--mono);font-size:13px">${UI.esc(secret)}</pre></div>
              <div class="row mt-8"><button class="btn btn-primary btn-sm" id="copy-fresh-key">${UI.icon('copy', 13)} Copy key</button></div>
            </div>
          </div>`;
          slot.querySelector('#copy-fresh-key').addEventListener('click', () => {
            navigator.clipboard.writeText(secret).then(() => UI.toast('Copied to clipboard', 'ok'));
          });
        }
      } catch (e) {
        createBtn.disabled = false;
        UI.toast('Could not create API key', 'err');
      }
    });
  }

  function renderApi(host) {
    const base = location.origin;
    const snippet = `# Scan a directory and fail the build on any critical finding
python -m aegis ./src --max-critical 0 --max-high 3

# Machine-readable output for GitHub code scanning
python -m aegis ./src -f sarif -o aegis.sarif

# Scan via the API (no auth needed for snippets)
curl -s ${base}/api/scans/snippet \\
  -H 'Content-Type: application/json' \\
  -d '{"code":"os.system(input())","filename":"x.py"}' | jq .score`;

    host.innerHTML = `<div class="view">
      <div class="grid g-split">
        <div class="panel">
          <div class="panel-head"><h3>${UI.icon('code', 15)} CLI &amp; CI</h3>
            <button class="btn btn-sm btn-ghost" id="copy-cli" style="margin-left:auto">${UI.icon('copy', 13)} Copy</button></div>
          <div class="panel-body">
            <div class="code-block" style="max-height:none;padding:12px"><pre style="margin:0;white-space:pre-wrap;font-family:var(--mono);font-size:12px;line-height:1.7">${UI.esc(snippet)}</pre></div>
          </div>
        </div>
        <div class="panel">
          <div class="panel-head"><h3>${UI.icon('bolt', 15)} GitHub Actions</h3></div>
          <div class="panel-body">
            <div class="code-block" style="max-height:none;padding:12px"><pre style="margin:0;white-space:pre-wrap;font-family:var(--mono);font-size:12px;line-height:1.7">${UI.esc(`- name: Aegis security gate
  run: |
    pip install -r requirements.txt
    python -m aegis ./src \\
      --max-critical 0 --max-high 0 --min-score 80

- name: Upload SARIF
  if: always()
  uses: github/codeql-action/upload-sarif@v3
  with:
    sarif_file: aegis.sarif`)}</pre></div>
            <div class="hint mt-8">Exit code 1 fails the job, so insecure code cannot merge.</div>
          </div>
        </div>
      </div>

      <div class="panel mt-16">
        <div class="panel-head"><h3>Endpoints</h3>
          <a href="/docs" target="_blank" class="btn btn-sm" style="margin-left:auto">OpenAPI docs ↗</a></div>
        <div class="panel-body flush">
          ${[
            ['POST', '/api/scans/snippet', 'Scan an inline code snippet (no auth required)'],
            ['POST', '/api/scans/upload', 'Scan an uploaded file or .zip archive'],
            ['GET', '/api/scans', 'List your scans'],
            ['GET', '/api/scans/{id}', 'Full report with findings'],
            ['GET', '/api/scans/{id}/export?fmt=sarif', 'Export: sarif · json · markdown · html · pdf'],
            ['PATCH', '/api/findings/{id}', 'Triage: fixed / ignored / false-positive'],
            ['POST', '/api/ci/gate', 'Policy gate — returns 409 when the build should fail'],
            ['GET', '/api/stats', 'Aggregated posture metrics'],
            ['GET', '/api/rules', 'Full rule catalog'],
            ['POST', '/api/auth/login', 'JWT login'],
          ].map(([m, p, d]) => `
            <div class="list-row" style="cursor:default">
              <span class="badge" style="--sc:${m === 'GET' ? 'var(--accent)' : m === 'POST' ? 'var(--good)' : 'var(--medium)'};width:56px;justify-content:center">${m}</span>
              <div class="lr-main">
                <div class="lr-title mono" style="font-size:12.5px">${p}</div>
                <div class="lr-meta">${d}</div>
              </div>
            </div>`).join('')}
        </div>
      </div>
    </div>`;

    host.querySelector('#copy-cli').addEventListener('click', () => {
      navigator.clipboard.writeText(snippet).then(() => UI.toast('Copied to clipboard', 'ok'));
    });
  }

  /* ------------------------------------------------------------------ *
   * help & guide — onboarding reference available to every role
   * ------------------------------------------------------------------ */
  function renderHelp(host) {
    const role = roleOf();
    const roleLine = {
      admin: 'You run the platform: users, roles, projects, activity, reports and tickets all live in your Admin console.',
      user: 'Your workspace: upload code, run scans, read findings and download reports.',
      developer: 'You see only the projects an admin assigns to you — findings and fixes for those live here.',
      support: 'Your workspace is the ticket queue: reply to users, forward to developers and close issues.',
    }[role] || 'Run a scan to get started.';
    const sevRow = (c, name, meaning, action) => `
      <div class="help-sev-row">
        <span class="dot" style="background:var(--${c})"></span>
        <b>${name}</b><span>${meaning}</span><em>${action}</em>
      </div>`;
    host.innerHTML = `<div class="view help-view">
      <section class="panel help-sec">
        <div class="panel-head"><h3>Getting started</h3></div>
        <p class="help-lead">${roleLine}</p>
        <div class="help-steps">
          <div class="hstep"><b>1</b><div><strong>Run your first scan</strong>
            <span>Open <em>New scan</em> and paste a snippet, upload a ZIP, or paste a repository URL.</span></div></div>
          <div class="hstep"><b>2</b><div><strong>Read the findings</strong>
            <span>Every finding shows severity, the file and line, and the data-flow trace that proves it.</span></div></div>
          <div class="hstep"><b>3</b><div><strong>Fix, triage and report</strong>
            <span>Mark findings as you work, then generate a report in HTML, Markdown, JSON or SARIF.</span></div></div>
        </div>
        <button class="btn btn-primary" id="help-start">Start a scan</button>
      </section>

      <section class="panel help-sec">
        <div class="panel-head"><h3>Understanding severity</h3></div>
        ${sevRow('critical', 'Critical', 'Directly exploitable — remote code execution, auth bypass, exposed secrets.', 'Fix now; blocks the release.')}
        ${sevRow('high', 'High', 'Serious risk with a realistic attack path.', 'Fix before merge.')}
        ${sevRow('medium', 'Medium', 'Real weakness that needs context to exploit.', 'Schedule a fix.')}
        ${sevRow('low', 'Low', 'Minor issue or hardening opportunity.', 'Clean up when convenient.')}
        ${sevRow('info', 'Info', 'Context for reviewers — not a weakness by itself.', 'Review only.')}
      </section>

      <section class="panel help-sec">
        <div class="panel-head"><h3>Score, grade and verdict</h3></div>
        <p class="help-lead">Each scan gets a <b>0–100 score</b> (100 = no findings; risk points are
        damped logarithmically), a <b>grade</b> from A+ to F, and a <b>verdict</b> driven by the worst
        severity present: <b>Clean</b> → <b>Minor cleanup</b> → <b>Needs attention</b> →
        <b>Fix before merge</b> → <b>Block release</b>.</p>
      </section>

      <section class="panel help-sec">
        <div class="panel-head"><h3>Reading and downloading reports</h3></div>
        <p class="help-lead">Reports live under <em>Reports</em> (or a scan's detail page). Formats:
        <b>HTML</b> for sharing — open it and use Print → Save as PDF;
        <b>Markdown</b> for pull requests; <b>JSON</b> for tooling; <b>SARIF</b> for code-scanning
        platforms. Use <em>View</em> to preview a report in the browser and print it from there.</p>
      </section>

      <section class="panel help-sec">
        <div class="panel-head"><h3>Need help?</h3></div>
        <p class="help-lead">Open a ticket from <em>Support tickets</em> — the support team replies
        inside the app. Password resets are handled by an admin from
        <em>Admin console → Users &amp; roles</em>. Curious what the engine checks?
        Browse the <em>Rule catalog</em>.</p>
      </section>
    </div>`;
    host.querySelector('#help-start').addEventListener('click', () => go('scan'));
  }

  /* First-sign-in welcome: one dismissible overlay, role-aware copy. */
  function maybeWelcome() {
    try { if (localStorage.getItem('aegis.welcomed')) return; } catch { /* private mode */ }
    try { localStorage.setItem('aegis.welcomed', '1'); } catch { /* ignore */ }
    const u = AegisPlatformUser();
    const copy = {
      admin: ['Welcome, Admin', 'You run the platform — users, roles, projects, reports and tickets are in your Admin console.', 'Open Admin console', 'admin'],
      super_admin: ['Welcome, Super Admin', 'Platform ownership: roles, developer approvals, platform settings and the API customer base.', 'Open Super Admin panel', 'admin'],
      user: ['Welcome to AegisReview', '1. Create a project · 2. Upload a ZIP or paste code · 3. Run a scan · 4. Read findings & fixes · 5. Ask a developer for help when you need it.', 'Start your first project', 'scan'],
      developer: ['Welcome, Developer', 'Complete your profile, wait for approval if pending, then open assigned review requests, verify findings and confirm fixes.', 'Open My dashboard', 'developer'],
      support: ['Welcome, Support', 'Your workspace is the ticket desk — respond, forward and close tickets, and help users with AI configuration.', 'Open Support desk', 'support'],
    }[u.role] || ['Welcome', 'Run a scan to see your first results.', 'New scan', 'scan'];
    const el = document.createElement('div');
    el.className = 'welcome-overlay';
    el.innerHTML = `<div class="welcome-card" role="dialog" aria-label="Welcome">
      <div class="brand-mark">
        <svg viewBox="0 0 24 24" fill="none" stroke="#04121b" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 3 5 6v5.5c0 4.4 2.9 8.2 7 9.5 4.1-1.3 7-5.1 7-9.5V6l-7-3z"/><path d="m9 12 2 2 4-4"/>
        </svg>
      </div>
      <h3>${copy[0]}</h3>
      <p>${copy[1]}</p>
      <div class="welcome-actions">
        <button class="btn btn-ghost" id="welcome-help">Open guide</button>
        <button class="btn btn-primary" id="welcome-go">${copy[2]}</button>
      </div></div>`;
    document.body.appendChild(el);
    el.querySelector('#welcome-go').addEventListener('click', () => { el.remove(); go(copy[3]); });
    el.querySelector('#welcome-help').addEventListener('click', () => { el.remove(); go('help'); });
  }
  function AegisPlatformUser() { return AegisAPI.user() || {}; }

  /* ------------------------------------------------------------------ *
   * auth
   * ------------------------------------------------------------------ */
  /* register role picker — user/developer/support only (admin is granted
     by an existing admin, never chosen here) */
  function setAuthRole(role) {
    state.authRole = role;
    document.querySelectorAll('.type-card').forEach((el) => {
      const on = el.dataset.role === role;
      el.classList.toggle('on', on);
      el.setAttribute('aria-pressed', String(on));
    });
    const devFields = document.getElementById('dev-fields');
    if (devFields) devFields.classList.toggle('hide', role !== 'developer');
  }

  function showAuth(mode = 'login', note = '') {
    state.authMode = mode;
    document.getElementById('boot-splash')?.classList.add('hide');
    document.getElementById('auth-screen').classList.remove('hide');
    document.getElementById('app').classList.add('hide');
    const isLogin = mode === 'login';
    const isRegister = mode === 'register';
    const isReset = mode === 'reset';
    document.getElementById('auth-title').textContent =
      isLogin ? 'Welcome back!' : (isReset ? 'Set a new password' : 'Create account');
    document.getElementById('auth-title').className = 'auth';
    document.getElementById('auth-sub').textContent = isLogin
      ? 'Continue to your security workspace.'
      : (isReset
        ? 'Pick a fresh password — signing in uses it from now on.'
        : 'Create your account to start scanning.');
    document.getElementById('name-field').classList.toggle('hide', !isRegister);
    document.getElementById('role-field').classList.toggle('hide', !isRegister);
    document.getElementById('confirm-field').classList.toggle('hide', !(isRegister || isReset));
    document.getElementById('terms-field').classList.toggle('hide', !isRegister);
    document.getElementById('remember-row').classList.toggle('hide', !isLogin);
    document.getElementById('auth-password').setAttribute('autocomplete', isLogin ? 'current-password' : 'new-password');
    if (isRegister) setAuthRole('user');
    document.getElementById('auth-submit').textContent =
      isRegister ? 'Create account' : (isReset ? 'Update password' : 'Sign in');
    document.getElementById('auth-switch-text').textContent = isLogin ? 'Don’t have an account?' : 'Already have an account?';
    document.getElementById('auth-switch-link').textContent = isLogin ? 'Create one' : 'Sign in';
    /* Social sign-in is always offered on login + signup: the Google
       button renders unconditionally (an unconfigured deployment answers
       with a clear error — see the providers block in boot()). */
    const showSocial = isLogin || isRegister;
    document.getElementById('oauth-block').classList.toggle('hide', !showSocial);
    /* strength meter helps on BOTH new-password modes (register + reset) */
    const wantsStrength = isRegister || isReset;
    document.getElementById('pw-strength').classList.toggle('hide', !wantsStrength);
    document.getElementById('pw-strength').classList.toggle('show', wantsStrength);
      document.getElementById('auth-error').classList.remove('show');
      document.getElementById('resend-line').classList.add('hide');
      document.getElementById('email-field').classList.toggle('hide', isReset);
      const noteBox = document.getElementById('auth-note');
    noteBox.textContent = note || '';
    noteBox.classList.toggle('show', !!note);
  }

  /* Failure paths land in the red error box (never the neutral note). */
  function showLoginError(msg) {
    showAuth('login');
    const box = document.getElementById('auth-error');
    box.textContent = msg;
    box.classList.add('show');
  }

  /* Render the sidebar for the signed-in role. */
  function buildRail() {
    const role = roleOf();
    const groups = ROLE_NAV[role] || ROLE_NAV.user;
    document.getElementById('rail-nav').innerHTML = groups.map(g => `
      <div class="nav-label">${g.group}</div>
      ${g.items.map(it => `
        <div class="nav-item" data-view="${it.view}">${navSvg(it.icon)}<span>${it.label}</span></div>`).join('')}
    `).join('');
  }

  /* Legal renewal: users whose recorded acceptance predates the current
     Terms/Privacy versions get a one-time, non-blocking prompt after
     sign-in. Existing users are never locked out — "Not now" dismisses. */
  let legalPromptShown = false;
  async function maybeLegalRenewalPrompt() {
    if (legalPromptShown || !AegisAPI.user()) return;
    legalPromptShown = true;
    let consent = null;
    try { consent = await AegisAPI.consent(); } catch { return; }
    if (!consent || consent.accepted !== false) return;
    const wrap = document.createElement('div');
    wrap.className = 'modal-overlay';
    wrap.setAttribute('role', 'dialog');
    wrap.setAttribute('aria-modal', 'true');
    wrap.setAttribute('aria-label', 'Updated Terms of Service');
    wrap.innerHTML = `
      <div class="modal legal-renewal-modal">
        <h3 class="onb-h">Our Terms &amp; Privacy Policy have changed</h3>
        <div class="onb-intro">
          <p>Please review the updated
          <a href="/terms" target="_blank" rel="noopener">Terms of Service</a> and
          <a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a>
          (they open in a new tab). You can keep working meanwhile.</p>
        </div>
        <div class="field">
          <label class="check-line" for="legal-renewal-cb">
            <input id="legal-renewal-cb" type="checkbox">
            <span>I have read and agree to the updated <a href="/terms" target="_blank" rel="noopener">Terms of Service</a> and <a href="/privacy" target="_blank" rel="noopener">Privacy Policy</a>.</span>
          </label>
        </div>
        <div class="onb-actions">
          <button class="btn" id="legal-renewal-later">Not now</button>
          <button class="btn btn-primary" id="legal-renewal-agree" disabled>Agree &amp; continue</button>
        </div>
      </div>`;
    document.body.appendChild(wrap);
    const cb = wrap.querySelector('#legal-renewal-cb');
    const agree = wrap.querySelector('#legal-renewal-agree');
    const close = () => wrap.remove();
    cb.addEventListener('change', () => { agree.disabled = !cb.checked; });
    wrap.querySelector('#legal-renewal-later').addEventListener('click', close);
    agree.addEventListener('click', async () => {
      agree.disabled = true; agree.innerHTML = '<span class="spinner"></span>';
      try { await AegisAPI.acceptConsent(); close(); UI.toast('Thanks — consent recorded', 'ok'); }
      catch (e) {
        agree.disabled = false;
        agree.textContent = 'Agree & continue';
        UI.toast(e.message || 'Could not record consent', 'err');
      }
    });
  }

  function showApp() {
    document.getElementById('boot-splash')?.classList.add('hide');
    document.getElementById('auth-screen').classList.add('hide');
    document.getElementById('app').classList.remove('hide');
    maybeLegalRenewalPrompt();
    const u = AegisAPI.user();
    if (u) {
      document.getElementById('user-name').textContent = u.full_name;
      document.getElementById('user-role').textContent = u.role;
      document.getElementById('user-avatar').textContent = (u.full_name || 'U').slice(0, 1).toUpperCase();
    }
    buildRail();
    refreshBell();
    routeFromLocation(false);
    maybeWelcome();
    /* §17-D: first-time accounts are routed into guided onboarding ONCE,
       on the home view only — never after in-app navigation, never for
       bootstrapped staff, and never over a deep link (settings, chat, …) */
    const u2 = AegisAPI.user();
    if (u2 && !state.onboardingRouted && !u2.onboarding_completed
        && (u2.role === 'user' || u2.role === 'developer')) {
      state.onboardingRouted = true;
      const homePaths = ['/app', '/app/overview', '/app/dashboard', '/app/developer'];
      if (homePaths.includes(location.pathname)) go('onboarding');
    }
  }

  async function boot() {
    try {
      const js = await AegisAPI.jobsStatus();
      state.backgroundJobs = !!js.background_jobs;
    } catch { state.backgroundJobs = false; }
    /* delegated: the rail is rebuilt per role */
    document.getElementById('rail-nav').addEventListener('click', (e) => {
      const el = e.target.closest('.nav-item');
      if (el && el.dataset.view) go(el.dataset.view);
    });
    window.addEventListener('popstate', () => routeFromLocation(false));
    document.getElementById('quick-scan').addEventListener('click', () => go('scan'));
    document.getElementById('bell').addEventListener('click', () => go('notifications'));
    document.getElementById('nav-profile').addEventListener('click', () => go('profile'));

    /* mobile rail drawer */
    const railToggle = document.getElementById('rail-toggle');
    const appShell = document.getElementById('app');
    if (railToggle && appShell) {
      railToggle.addEventListener('click', (e) => {
        e.stopPropagation();
        appShell.classList.toggle('rail-open');
      });
      appShell.addEventListener('click', (e) => {
        if (e.target === appShell) appShell.classList.remove('rail-open');
      });
      document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') appShell.classList.remove('rail-open');
      });
    }

    document.getElementById('logout').addEventListener('click', () => {
      AegisAPI.logout();
      history.replaceState({}, '', '/app');
      showAuth('login', 'You have been signed out.');
    });

    /* expired refresh token → back to sign-in with a clear reason */
    AegisAPI.onSessionEnd(() => {
      history.replaceState({}, '', '/app');
      showAuth('login', 'Your session expired. Please sign in again.');
    });

    document.getElementById('theme-toggle').addEventListener('click', (e) => {
      const btn = e.target.closest('[data-theme-set]');
      if (!btn) return;
      const theme = btn.dataset.themeSet;
      document.documentElement.setAttribute('data-theme', theme);
      localStorage.setItem('aegis.theme', theme);
      document.querySelectorAll('[data-theme-set]').forEach(b => b.classList.toggle('on', b === btn));
    });

    const savedTheme = localStorage.getItem('aegis.theme') || 'dark';
    document.documentElement.setAttribute('data-theme', savedTheme);
    document.querySelectorAll('[data-theme-set]').forEach(b =>
      b.classList.toggle('on', b.dataset.themeSet === savedTheme));

    document.getElementById('auth-switch-link').addEventListener('click', (e) => {
      e.preventDefault();
      showAuth(state.authMode === 'login' ? 'register' : 'login');
    });

    document.getElementById('role-picks').addEventListener('click', (e) => {
      const pick = e.target.closest('.type-card');
      if (pick) setAuthRole(pick.dataset.role);
    });

    /* password visibility toggle */
    document.getElementById('pw-toggle').addEventListener('click', () => {
      const inp = document.getElementById('auth-password');
      const showing = inp.type === 'text';
      inp.type = showing ? 'password' : 'text';
      const btn = document.getElementById('pw-toggle');
      btn.classList.toggle('on', !showing);
      btn.setAttribute('aria-label', showing ? 'Show password' : 'Hide password');
      btn.title = showing ? 'Show password' : 'Hide password';
    });

    /* forgot password — honest state: no mail service in this stack */
    document.getElementById('auth-forgot').addEventListener('click', async (e) => {
      e.preventDefault();
      const noteBox = document.getElementById('auth-note');
      const email = document.getElementById('auth-email').value.trim();
      document.getElementById('auth-error').classList.remove('show');
      if (!email.includes('@')) {
        noteBox.textContent = 'Enter your email address first, then request a reset link.';
        noteBox.classList.add('show');
        return;
      }
      try {
        /* the server answers honestly: real link when SMTP is configured,
           the admin-reset note when it is not — never a pretend "sent" */
        const r = await AegisAPI.forgot(email);
        noteBox.textContent = r.detail;
        noteBox.classList.add('show');
      } catch (err) {
        noteBox.textContent = err.message || 'Could not request a reset link. Try again.';
        noteBox.classList.add('show');
      }
    });

    /* resend verification — shown only when the server rejected sign-in
       for an unverified address (see submit handler below) */
    document.getElementById('resend-verify').addEventListener('click', async (e) => {
      e.preventDefault();
      const noteBox = document.getElementById('auth-note');
      const email = document.getElementById('auth-email').value.trim();
      if (!email.includes('@')) {
        noteBox.textContent = 'Enter your email address first.';
        noteBox.classList.add('show');
        return;
      }
      try {
        const r = await AegisAPI.resendVerify(email);
        noteBox.textContent = r.detail;
        noteBox.classList.add('show');
      } catch (err) {
        noteBox.textContent = err.message || 'Could not resend the email. Try again.';
        noteBox.classList.add('show');
      }
    });

    /* caps lock — real modifier state, avoids failed sign-ins from case slips */
    const pwField = document.getElementById('auth-password');
    const capsWarn = document.getElementById('caps-warn');
    if (pwField && capsWarn) {
      pwField.addEventListener('keyup', (e) => {
        const on = typeof e.getModifierState === 'function' && e.getModifierState('CapsLock');
        capsWarn.classList.toggle('show', !!on);
      });
      pwField.addEventListener('blur', () => capsWarn.classList.remove('show'));
    }

    /* password strength — register mode only, computed from the actual input */
    const psBox = document.getElementById('pw-strength');
    const psBars = document.getElementById('ps-bars');
    const psLabel = document.getElementById('ps-label');
    if (pwField && psBox && psBars && psLabel) {
      pwField.addEventListener('input', () => {
        if (psBox.classList.contains('hide')) return;
        const v = pwField.value;
        let s = 0;
        if (v.length >= 8) s += 1;
        if (v.length >= 12) s += 1;
        if (/[a-z]/.test(v) && /[A-Z]/.test(v)) s += 1;
        if (/\d/.test(v) && /[^A-Za-z0-9]/.test(v)) s += 1;
        if (!v) s = 0;
        const level = Math.min(s, 4);
        const labels = ['enter password', 'weak', 'fair', 'good', 'strong'];
        psLabel.textContent = labels[level];
        [...psBars.children].forEach((bar, i) => {
          bar.classList.toggle('on', i < level && level > 0);
          bar.setAttribute('data-lv', String(level || 1));
        });
      });
    }

    document.getElementById('auth-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const email = document.getElementById('auth-email').value.trim();
      const password = document.getElementById('auth-password').value;
      const name = document.getElementById('auth-name').value.trim();
      const errBox = document.getElementById('auth-error');
      const submit = document.getElementById('auth-submit');
      errBox.classList.remove('show');
      document.getElementById('auth-note').classList.remove('show');
      /* client-side validation with specific messages */
      if (state.authMode !== 'reset' && (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email))) {
        errBox.textContent = 'Enter a valid email address, e.g. you@company.com.';
        errBox.classList.add('show'); return;
      }
      if (password.length < 8) {
        errBox.textContent = 'Password must be at least 8 characters.';
        errBox.classList.add('show'); return;
      }
      if (state.authMode === 'register' && !name) {
        errBox.textContent = 'Enter your full name.';
        errBox.classList.add('show'); return;
      }
      if ((state.authMode === 'register' || state.authMode === 'reset')
          && password !== document.getElementById('auth-confirm').value) {
        errBox.textContent = 'Passwords do not match.';
        errBox.classList.add('show'); return;
      }
      if (state.authMode === 'register' && !document.getElementById('auth-terms').checked) {
        errBox.textContent = 'Please accept the terms of service to create your account.';
        errBox.classList.add('show'); return;
      }
      submit.disabled = true;
      submit.innerHTML = '<span class="spinner"></span>';
      try {
        if (state.authMode === 'reset') {
          /* success toast + navigation only after the server confirms */
          await AegisAPI.resetPassword(state.resetToken, password);
          state.resetToken = '';
          UI.toast('Password updated', 'ok');
          showAuth('login', 'Password updated — sign in with your new password.');
        } else if (state.authMode === 'login') {
          await AegisAPI.login(email, password, document.getElementById('auth-remember')?.checked !== false);
          UI.toast('Welcome back', 'ok');
          showApp();
        } else {
          const devPayload = state.authRole === 'developer' ? {
            headline: document.getElementById('auth-headline')?.value.trim() || '',
            expertise: document.getElementById('auth-expertise')?.value.trim() || '',
            experience_level: document.getElementById('auth-exp-level')?.value || null,
            portfolio_url: document.getElementById('auth-portfolio')?.value.trim() || '',
            introduction: document.getElementById('auth-intro')?.value.trim() || '',
            requested_permissions: [...document.querySelectorAll('#auth-dev-perms input[name="reqperm"]:checked')].map(i => i.value),
          } : undefined;
          if (state.authRole === 'developer' && !devPayload.headline) {
            errBox.textContent = 'Add a short professional headline — reviewers use it to evaluate your application.';
            errBox.classList.add('show');
            submit.disabled = false;
            submit.textContent = 'Create account';
            return;
          }
          const d = await AegisAPI.register(email, name || email.split('@')[0], password, state.authRole, devPayload,
            document.getElementById('auth-terms').checked);
          UI.toast('Account created — you are signed in', 'ok');
          showApp();
          if (d?.user?.developer_request_status === 'pending') {
            UI.toast('Developer application submitted — pending approval', 'info');
          }
        }
      } catch (err) {
        errBox.textContent = err.message || 'Sign in failed. Try again.';
        errBox.classList.add('show');
        /* unverified e-mail → offer the resend action (server said so) */
        document.getElementById('resend-line').classList.toggle('hide',
          !(err.status === 403 && /verif/i.test(err.message || '')));
      } finally {
        submit.disabled = false;
        submit.textContent = state.authMode === 'login' ? 'Sign in'
          : (state.authMode === 'reset' ? 'Update password' : 'Create account');
      }
    });

    /* ---- auth handoffs from email links & OAuth providers ---- */
    const q = new URLSearchParams(location.search);
    const otc = q.get('otc');
    const oauthErr = q.get('oauth_error');
    const resetTok = q.get('reset');
    const verifyTok = q.get('verify');
    if (otc || oauthErr || resetTok || verifyTok) {
      history.replaceState({}, '', location.pathname);
    }
    if (otc) {
      /* single-use code from the OAuth callback — exchange it for a real
         session; success message only after the server confirms */
      try {
        const d = await AegisAPI.oauthExchange(otc);
        AegisAPI.setAuth(d);
        UI.toast('Signed in', 'ok');
        showApp();
        return;
      } catch (err) {
        showLoginError(err.message || 'Sign-in failed. Please try again.');
        return;
      }
    }
    if (oauthErr) {
      showLoginError(oauthErr);
      return;
    }
    if (verifyTok) {
      try {
        const r = await AegisAPI.verifyEmail(verifyTok);
        showAuth('login', r.detail || 'Email verified — sign in now.');
      } catch (err) {
        showLoginError(err.message || 'This verification link is invalid or has expired.');
      }
      return;
    }
    if (resetTok) {
      state.resetToken = resetTok;
      showAuth('reset');
      return;
    }

    /* Social buttons: Google is ALWAYS visible on login + signup (product
       requirement) — configured deployments run the real flow, unconfigured
       ones answer with a clear error (never hidden, never fake success).
       Other providers render only when the server reports them configured. */
    const authError = (msg) => {
      const box = document.getElementById('auth-error');
      if (box) { box.textContent = msg; box.classList.add('show'); }
    };
    try {
      const prov = await AegisAPI.oauthProviders();
      let anyOn = false;
      document.querySelectorAll('.oauth-btn').forEach((btn) => {
        const p = btn.dataset.provider;
        if (p === 'google') {
          anyOn = true;
          btn.classList.remove('hide');
          btn.disabled = false;
          btn.title = 'Continue with Google';
          btn.addEventListener('click', () => {
            if (prov.google_redirect) {
              btn.disabled = true;
              btn.setAttribute('aria-busy', 'true');
              const label = btn.querySelector('span');
              if (label) label.textContent = 'Redirecting…';
              location.href = '/api/auth/oauth/google';
            } else if (prov.google) {
              authError('Google sign-in could not be loaded right now. Please use email sign-in, or contact support.');
            } else {
              authError('Google sign-in is not configured on this deployment yet. Please use email sign-in, or contact support.');
            }
          });
          return;
        }
        if (prov[p]) {
          anyOn = true;
          btn.classList.remove('hide');
          btn.disabled = false;
          btn.title = `Continue with ${p.charAt(0).toUpperCase() + p.slice(1)}`;
          btn.addEventListener('click', () => { location.href = '/api/auth/oauth/' + p; });
        } else {
          btn.classList.add('hide');
        }
      });
      /* Google Identity Services: official Google-rendered button (FedCM).
         Enabled only when the server reports Google configured AND exposes
         its public client id; the redirect-based Google button above is then
         hidden so exactly one Google flow is offered. */
      if (prov.google && prov.google_client_id) {
        anyOn = true;
        document.querySelector('.oauth-btn[data-provider="google"]')?.classList.add('hide');
        const gisEl = document.getElementById('gis-button');
        gisEl.classList.remove('hide');
        let gisBusy = false;                       /* no duplicate auth requests */
        const gisError = (msg) => showLoginError(msg || 'Google sign-in failed. Please try again.');
        const gisCallback = async (response) => {
          if (gisBusy) return;
          if (!response || !response.credential) return;  /* user dismissed the prompt */
          gisBusy = true;
          gisEl.style.opacity = '0.6';
          try {
            const { nonce } = await AegisAPI.gisNonce();
            const d = await AegisAPI.googleGis(response.credential, nonce);
            UI.toast('Signed in with Google', 'ok');
            showApp();
          } catch (err) {
            gisError(err && err.message);
          } finally {
            gisBusy = false;
            gisEl.style.opacity = '';
          }
        };
        try {
          const s = document.createElement('script');
          s.src = 'https://accounts.google.com/gsi/client';
          s.async = true; s.defer = true;
          s.onload = () => {
            if (!(window.google && google.accounts && google.accounts.id)) return;
            google.accounts.id.initialize({
              client_id: prov.google_client_id,
              callback: gisCallback,
              use_fedcm_for_prompt: true,          /* FedCM-based, per Google's current guidance */
              auto_select: true,                  /* returning users: one-click re-auth */
            });
            google.accounts.id.renderButton(gisEl, {
              type: 'standard', theme: 'outline', size: 'large',
              text: 'continue_with', shape: 'pill', logo_alignment: 'left',
              width: gisEl.clientWidth > 60 ? Math.min(gisEl.clientWidth, 400) : 320,
            });
          };
          s.onerror = () => {
            gisEl.classList.add('hide');
            /* GIS CDN blocked: fall back to the always-visible redirect
               button; its click handler runs the real flow when configured
               and explains honestly when it is not. */
            document.querySelector('.oauth-btn[data-provider="google"]')?.classList.remove('hide');
          };
          document.head.appendChild(s);
        } catch {
          gisEl.classList.add('hide');
          document.querySelector('.oauth-btn[data-provider="google"]')?.classList.remove('hide');
        }
      }
      state.oauthAny = anyOn;
    } catch {
      state.oauthAny = false; /* providers endpoint unreachable */
      const gbtn = document.querySelector('.oauth-btn[data-provider="google"]');
      if (gbtn) {
        gbtn.classList.remove('hide');
        gbtn.addEventListener('click', () =>
          authError('Google sign-in is unavailable right now. Please use email sign-in, or contact support.'));
      }
    }

    if (AegisAPI.isAuthed()) {
      try {
        const u = await AegisAPI.me();
        AegisAPI.setAuth({
          access_token: AegisAPI.tokens.access,
          refresh_token: AegisAPI.tokens.refresh,
          user: u,
        });
        showApp();
      } catch {
        AegisAPI.logout();
        showAuth('login');
      }
    } else {
      const wantRegister = q.get('mode') === 'register' || q.get('mode') === 'signup';
      showAuth(wantRegister ? 'register' : 'login');
    }
  }

  window.AegisGo = go;
  window.AegisOpenScan = openScan;
  document.addEventListener('DOMContentLoaded', boot);
})();
