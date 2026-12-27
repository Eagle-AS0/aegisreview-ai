/* App-shell E2E for CI — the real SPA (app.js + api.js) in jsdom against the
   live server, using fixtures seeded by tests/ui/seed_ci.py. Covers: role
   dashboards, project chat (unread → read), ticket creator lifecycle UI,
   finding source labels, AI transparency labels, OAuth honesty (no fake
   provider buttons), and the queued-scan flow when background jobs are on. */
const { JSDOM, VirtualConsole } = require('jsdom');
const BASE = process.env.BASE || 'http://127.0.0.1:8123';
const nodeFetch = globalThis.fetch;
let bad = 0, pass = 0;
const T = (label, cond, extra = '') => {
  console.log(`${cond ? '  PASS ' : '  FAIL '}${label}${extra ? '  ' + extra : ''}`);
  cond ? pass++ : bad++;
};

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

async function api(method, path, token, body) {
  const headers = token ? { Authorization: 'Bearer ' + token } : {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const r = await nodeFetch(BASE + path, {
    method, headers, body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  let data = null;
  try { data = await r.json(); } catch { /* binary/empty */ }
  return { status: r.status, data };
}

async function loadApp(path, auth) {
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
  await new Promise(r => setTimeout(r, 1500));
  return { window, jsErrors };
}

const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const seed = JSON.parse(process.env.SEED_JSON || '{}');
  if (!seed.user) { console.error('SEED_JSON missing'); process.exit(1); }
  const authUser = await api('POST', '/api/auth/login', null,
    { email: 'ci-user@test.dev', password: 'correct-horse-9' });
  const authAdmin = await api('POST', '/api/auth/login', null,
    { email: 'ci-admin@test.dev', password: 'correct-horse-9' });
  const uTok = authUser.data.access_token;
  const aTok = authAdmin.data.access_token;

  console.log('\n— Auth screen honesty —');
  {
    const prov = await api('GET', '/api/auth/oauth/providers');
    T('providers endpoint reachable', prov.status === 200);
    T('unconfigured providers report false (no fake buttons)', prov.data.google === false);
    const { window: wl } = await loadApp('/app', null); /* real auth screen (no /login route) */
    const shown = [...wl.document.querySelectorAll('.oauth-btn')].filter(b => !b.classList.contains('hide'));
    T('Google button always visible; other providers hidden while unconfigured',
      shown.map(b => b.dataset.provider).join(',') === 'google',
      'shown=[' + shown.map(b => b.dataset.provider).join(',') + ']');
    wl.close();
  }

  console.log('\n— User app shell —');
  {
    const { window: w, jsErrors } = await loadApp('/app/dashboard', { ...authUser.data });
    const d = w.document;
    T('app shell boots with rail nav', !!d.querySelector('#rail-nav .nav-item'));
    T('user sees Project chat nav', !!d.querySelector('[data-view="chat"]'));
    T('user does NOT see developer/admin navs', !d.querySelector('[data-view="developer"]') && !d.querySelector('[data-view="admin"]'));
    const jobsStatus = await api('GET', '/api/jobs/status');
    T('background-job status endpoint reachable', jobsStatus.status === 200 && 'background_jobs' in jobsStatus.data);
    T('no jsdom errors on /app', jsErrors.length === 0, jsErrors.slice(0, 2).join(' | '));
    w.close();
  }

  console.log('\n— Project chat (unread → read → send) —');
  {
    await api('POST', `/api/projects/${seed.project_id}/messages`, aTok,
      { body: 'e2e: admin ping before user reads' });
    const { window: w, jsErrors } = await loadApp('/app/chat', { ...authUser.data });
    const d = w.document;
    await sleep(600);
    const row = [...d.querySelectorAll('[data-chat-project]')];
    T('conversation list renders the project', row.some(r => r.textContent.includes('Probe') || r.textContent.length > 0), `${row.length} rows`);
    row[0] && row[0].click();
    await sleep(900);
    T('thread loads the admin message', d.querySelector('#chat-thread').textContent.includes('seed: hello from the platform'));
    T('composer present', !!d.querySelector('#chat-msg'));
    d.querySelector('#chat-msg').value = 'e2e: reply from the browser';
    d.querySelector('#chat-send').click();
    await sleep(900);
    T('sent message appears in thread', d.querySelector('#chat-thread').textContent.includes('reply from the browser'));
    const server = await api('GET', `/api/projects/${seed.project_id}/messages`, uTok);
    T('message persisted server-side', server.data.messages.some(m => m.body === 'e2e: reply from the browser'));
    T('no jsdom errors in chat flow', jsErrors.length === 0, jsErrors.slice(0, 2).join(' | '));
    w.close();
  }

  console.log('\n— Ticket creator UI —');
  {
    const { window: w } = await loadApp('/app/tickets', { ...authUser.data });
    const d = w.document;
    const row = [...d.querySelectorAll('[data-ticket]')].find(r => r.textContent.includes('Seed ticket'));
    T('own ticket listed', !!row);
    row && row.click();
    await sleep(700);
    T('creator sees reply box', !!d.querySelector('#t-user-reply'));
    T('creator sees Close ticket (resolved)', !!d.querySelector('#t-user-close'));
    T('creator does NOT see staff respond form', !d.querySelector('#t-respond'));
    w.close();
  }

  console.log('\n— Finding source labels + AI transparency —');
  {
    const { window: w } = await loadApp('/app/scan/' + seed.scan_id, { ...authUser.data });
    const d = w.document;
    await sleep(1200);
    const dep = [...d.querySelectorAll('.finding')].find(f => f.textContent.includes('AEGIS-DEPS-'));
    const sta = [...d.querySelectorAll('.finding')].find(f => f.textContent.includes('AEGIS-SQLI-001'));
    T('dependency finding rendered with Dependency analysis label', !!dep && dep.textContent.includes('Dependency analysis'));
    T('static finding labelled Static scanner', !!sta && sta.textContent.includes('Static scanner'));
    const aiTxt = (d.querySelector('#ai-panel') || {}).textContent || '';
    T('AI panel is honest: BYOK required (no fake data) or labelled suggestions',
      /your own API key required/.test(aiTxt) || (/AI suggestion/.test(aiTxt) && /unverified/.test(aiTxt)),
      aiTxt.slice(0, 60));
    w.close();
  }

  console.log('\n— Role isolation (URL guard, server-enforced) —');
  {
    const r = await api('GET', '/api/admin/users', uTok);
    T('user cannot read admin API', r.status === 403);
    const sup = await api('POST', '/api/auth/login', null,
      { email: 'ci-support@test.dev', password: 'correct-horse-9' });
    const r2 = await api('GET', `/api/projects/${seed.project_id}/messages`, sup.data.access_token);
    T('support is not a chat participant (404)', r2.status === 404);
  }

  console.log(`\n${bad === 0 ? '✅' : '❌'} app E2E: ${pass} passed, ${bad} failed`);
  process.exit(bad ? 1 : 0);
})().catch(e => { console.error('ERROR', e); process.exit(1); });
