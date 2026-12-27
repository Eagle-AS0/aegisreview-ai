/* Super Admin SPA regression (2026-12-27 recovery): the owner role used to
   be locked out of the SPA admin console entirely (ROLE_HOME / ROLE_NAV had
   no super_admin entry and renderAdmin rejected every role but 'admin'),
   which presented as "admin login breaks" even though credentials were fine.
   Boots the real SPA in jsdom as the seeded Super Admin and asserts the
   admin console + Developer Management tab render. */
const fs = require('fs');
const { JSDOM, VirtualConsole } = require('jsdom');
const BASE = process.env.BASE || 'http://127.0.0.1:8123';
const nodeFetch = globalThis.fetch;
let bad = 0, pass = 0;
const T = (label, cond, extra = '') => {
  console.log(`${cond ? '  PASS ' : '  FAIL '}${label}${extra ? '  ' + extra : ''}`);
  cond ? pass++ : bad++;
};

function fixturePassword() {
  if (process.env.SUPER_ADMIN_PASSWORD) return process.env.SUPER_ADMIN_PASSWORD;
  const src = fs.readFileSync('tests/ui/seed_ci.py', 'utf8');
  const m = src.match(/"email":\s*"owner@ci\.dev",\s*"password":\s*"([^"]+)"/);
  return m ? m[1] : '';
}

function makeCtxStub() {
  const noop = () => {};
  const grad = { addColorStop: noop };
  return {
    fillStyle: '', strokeStyle: '', lineWidth: 1, globalAlpha: 1,
    setTransform: noop, clearRect: noop, fillRect: noop, strokeRect: noop,
    beginPath: noop, moveTo: noop, lineTo: noop, stroke: noop, fill: noop,
    arc: noop, rect: noop, closePath: noop, save: noop, restore: noop,
    createRadialGradient: () => grad, createLinearGradient: () => grad,
  };
}

async function api(method, path, body) {
  const r = await nodeFetch(BASE + path, {
    method, headers: { 'Content-Type': 'application/json' },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  let data = null;
  try { data = await r.json(); } catch { /* binary/empty */ }
  return { status: r.status, data };
}

async function loadApp(path, auth, settleMs = 2600) {
  const vc = new VirtualConsole();
  const jsErrors = [];
  vc.on('jsdomError', e => { if (!/Could not load link|fonts\.googleapis/.test(e.message)) jsErrors.push(e.message); });
  vc.on('error', (...a) => jsErrors.push('console.error: ' + a.join(' ')));
  const html = await (await nodeFetch(BASE + path)).text();
  const dom = new JSDOM(html, {
    url: BASE + path, runScripts: 'dangerously', resources: 'usable', pretendToBeVisual: true,
    virtualConsole: vc,
    beforeParse(w) {
      w.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
      w.scrollTo = () => {};
      w.Element.prototype.scrollIntoView = () => {};
      w.HTMLCanvasElement.prototype.getContext = () => makeCtxStub();
      if (auth) {
        w.localStorage.setItem('aegis.tokens', JSON.stringify({
          access: auth.access_token, refresh: auth.refresh_token, user: auth.user,
        }));
      }
    },
  });
  const { window } = dom;
  window.fetch = (u, o) => nodeFetch(String(u).startsWith('http') ? u : BASE + u, o);
  window.FormData = globalThis.FormData;
  window.AbortController = globalThis.AbortController;
  await new Promise(r => window.addEventListener('load', r));
  await new Promise(r => setTimeout(r, settleMs));
  return { window, jsErrors };
}

(async () => {
  console.log('\n— Super Admin SPA access —');
  const login = await api('POST', '/api/auth/login',
    { email: 'owner@ci.dev', password: fixturePassword() });
  T('super admin password login works (backend)', login.status === 200 && login.data.user.role === 'super_admin',
    `status=${login.status} role=${login.data && login.data.user && login.data.user.role}`);
  if (login.status !== 200) { console.log(`\n❌ superadmin SPA: ${pass} passed, ${bad} failed`); process.exit(1); }

  {
    const { window: w, jsErrors } = await loadApp('/app/admin', login.data);
    const d = w.document;
    T('admin console renders for super_admin (no lockout empty-state)',
      !!d.querySelector('#admin-tabs') && !d.body.textContent.includes('Admin privileges required'));
    T('Developer Management tab present in SPA admin console',
      !!d.querySelector('#admin-tabs .tab[data-tab="developers"]'));
    T('rail nav exposes the admin console to super_admin', !!d.querySelector('[data-view="admin"]'));
    T('no js errors on /app/admin as super_admin', jsErrors.length === 0, jsErrors.slice(0, 2).join(' | '));
    w.close();
  }
  {
    const { window: w } = await loadApp('/app', login.data);
    const d = w.document;
    T('post-login landing for super_admin is the admin console',
      !!d.querySelector('#admin-tabs') || (w.location.pathname || '').includes('admin'),
      `path=${w.location.pathname}`);
    w.close();
  }
  {
    const { window: w } = await loadApp('/app/developer', login.data);
    const d = w.document;
    T('developer workspace does not lock out super_admin',
      !d.body.textContent.includes('Developer role required'));
    w.close();
  }

  console.log(`\n${bad === 0 ? '✅' : '❌'} superadmin SPA: ${pass} passed, ${bad} failed`);
  process.exit(bad ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
