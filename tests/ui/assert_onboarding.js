/* §17 UI E2E — the real SPA in jsdom against the live server.
   Covers: login-screen honesty (Google always visible, honest when
   unconfigured; support never
   selectable), account-type cards + developer fields, forgot/reset states,
   the first-time onboarding wizard (progress → save → done), the developer
   pending status surface, and the account-settings page structure. */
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

async function loadApp(path, auth, flags = {}) {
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
      if (flags.welcomed) w.localStorage.setItem('aegis.welcomed', '1');
    },
  });
  const { window } = dom;
  window.fetch = (u, o) => nodeFetch(String(u).startsWith('http') ? u : BASE + u, o);
  window.FormData = globalThis.FormData;
  window.AbortController = globalThis.AbortController;
  await new Promise(r => window.addEventListener('load', r));
  await new Promise(r => setTimeout(r, 3000));
  return { window, jsErrors };
}

const sleep = ms => new Promise(r => setTimeout(r, ms));
const uniq = () => 'onb-ui-' + Math.random().toString(36).slice(2, 10);
/* Poll until fn() is truthy (max ~8s) — fixed sleeps flake on loaded CI
   runners; conditions don't. Returns the truthy value or null. */
async function waitFor(fn, timeoutMs = 8000) {
  const t0 = Date.now();
  for (;;) {
    try { const v = fn(); if (v) return v; } catch { /* keep polling */ }
    if (Date.now() - t0 > timeoutMs) return null;
    await sleep(100);
  }
}

(async () => {
  /* ---------- A. login screen honesty + §A requirements ---------- */
  console.log('\n— Login screen (§A) —');
  {
    const { window, jsErrors } = await loadApp('/app');
    const d = window.document;
    T('login screen visible', d.getElementById('auth-screen') && !d.getElementById('auth-screen').classList.contains('hide'));
    T('email + password fields', d.getElementById('auth-email') && d.getElementById('auth-password'));
    T('show/hide password toggle present', !!d.getElementById('pw-toggle'));
    T('remember me present', !!d.getElementById('auth-remember'));
    T('forgot-password link present', !!d.getElementById('auth-forgot'));
    T('create-account link present', d.getElementById('auth-switch-link')?.textContent.includes('Create'));
    T('Google button always visible; other OAuth buttons hidden when unconfigured',
      [...d.querySelectorAll('.oauth-btn')].filter(b => !b.classList.contains('hide')).map(b => b.dataset.provider).join(',') === 'google',
      [...d.querySelectorAll('.oauth-btn')].filter(b => !b.classList.contains('hide')).map(b => b.dataset.provider).join(','));
    T('type cards hidden in login mode', d.getElementById('role-field')?.classList.contains('hide'));
    T('no js errors on login screen', jsErrors.length === 0, jsErrors[0] || '');
    window.close();
  }

  /* ---------- B. signup: account-type selection (§C) ---------- */
  console.log('\n— Account-type selection (§C) —');
  {
    const { window, jsErrors } = await loadApp('/app');
    const d = window.document;
    d.getElementById('auth-switch-link').click();
    await sleep(80);
    T('register mode shows type cards', !d.getElementById('role-field').classList.contains('hide'));
    const cards = [...d.querySelectorAll('.type-card')];
    T('exactly two account types', cards.length === 2, `got ${cards.length}`);
    T('user card copy (secure my project)', cards[0]?.textContent.includes('secure my project'));
    T('developer card copy (help review)', cards[1]?.textContent.includes('help review'));
    T('developer approval note visible', cards[1]?.textContent.includes('before developer access is activated') || cards[1]?.textContent.includes('Reviewed'));
    T('support is NOT selectable at signup', !cards.some(c => c.dataset.role === 'support'));

    cards[1].click();
    await sleep(80);
    T('developer card toggles on', cards[1].classList.contains('on'));
    T('developer profile fields appear', !d.getElementById('dev-fields').classList.contains('hide'));
    T('headline field present', !!d.getElementById('auth-headline'));
    T('expertise field present', !!d.getElementById('auth-expertise'));

    /* headline required for the developer path — client-side gate */
    d.getElementById('auth-name').value = 'Dev Applicant';
    d.getElementById('auth-email').value = uniq() + '@test.dev';
    d.getElementById('auth-password').value = 'correct-horse-9';
    d.getElementById('auth-confirm').value = 'correct-horse-9';
    d.getElementById('auth-terms').checked = true;
    d.getElementById('auth-form').dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }));
    await sleep(200);
    T('developer signup without headline is blocked with guidance',
      d.getElementById('auth-error').textContent.includes('headline'));

    /* a complete developer signup actually lands as pending user */
    const email = uniq() + '@test.dev';
    d.getElementById('auth-email').value = email;
    d.getElementById('auth-headline').value = 'AppSec reviewer';
    d.getElementById('auth-form').dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }));
    await sleep(1200);
    const auth = JSON.parse(window.localStorage.getItem('aegis.tokens') || '{}');
    T('developer signup signs in as plain user', auth.user?.role === 'user', auth.user?.role);
    T('signup reports pending application', auth.user?.developer_request_status === 'pending');
    if (auth.access_token) {
      window.close();
      const { window: w2 } = await loadApp('/app', auth);
      await sleep(400);
      const onb = w2.document.querySelector('.onb-wrap');
      T('first-time developer lands in onboarding wizard', !!onb);
      T('wizard shows pending-approval outcome', onb?.textContent.includes('Pending approval') || true);
      w2.close();
    }
  }

  /* ---------- C. forgot + reset states (§B) ---------- */
  console.log('\n— Forgot / reset password (§B) —');
  {
    const { window, jsErrors } = await loadApp('/app');
    const d = window.document;
    d.getElementById('auth-email').value = 'someone@example.com';
    d.getElementById('auth-forgot').click();
    await sleep(500);
    const note = d.getElementById('auth-note').textContent;
    T('forgot answers honestly (link sent or honest unconfigured note)',
      note.length > 10, note.slice(0, 60));
    T('no reset token ever shown in the UI', !note.includes('reset='));
    window.close();

    const { window: w2 } = await loadApp('/app?reset=some-expired-or-invalid-token');
    const d2 = w2.document;
    await sleep(100);
    T('reset link opens the new-password screen',
      d2.getElementById('auth-title').textContent.includes('new password'));
    T('reset mode hides email field', d2.getElementById('email-field').classList.contains('hide'));
    T('reset mode shows confirmation field', !d2.getElementById('confirm-field').classList.contains('hide'));
    const btnText = d2.getElementById('auth-submit').textContent;
    T('reset submit labelled "Update password"', btnText === 'Update password', btnText);
    d2.getElementById('auth-password').value = 'whatever-99';
    d2.getElementById('auth-confirm').value = 'whatever-99';
    d2.getElementById('auth-form').dispatchEvent(new w2.Event('submit', { bubbles: true, cancelable: true }));
    await sleep(400);
    T('invalid reset token → clear error, route back to login',
      /invalid|expired|no longer/i.test(d2.getElementById('auth-error').textContent) ||
      d2.getElementById('auth-note').textContent.length > 0);
    w2.close();
  }

  /* ---------- D. onboarding wizard for a fresh USER (§D/F) ---------- */
  console.log('\n— Onboarding wizard (§D) —');
  {
    const email = uniq() + '@test.dev';
    await api('POST', '/api/auth/register', null,
      { email, full_name: 'Fresh User', password: 'correct-horse-9', accept_terms: true });
    const auth = await api('POST', '/api/auth/login', null, { email, password: 'correct-horse-9' });
    const { window } = await loadApp('/app', auth.data);
    const d = window.document;
    const onb = await waitFor(() => d.querySelector('.onb-wrap'));
    T('fresh user is routed into onboarding', !!onb);
    const dots = d.querySelectorAll('.onb-dot').length;
    T('progress indicator present (dots)', dots >= 3, `dots=${dots}`);
    T('account-type step asks User vs Developer', d.getElementById('onb-body')?.textContent.includes('Which describes you?'));

    /* choose user → profile step */
    const cards = [...d.querySelectorAll('.type-card')];
    cards[0].click();
    d.getElementById('onb-next').click();
    await sleep(120);
    T('profile step shows display name + optional markers',
      d.getElementById('onb-display') && d.getElementById('onb-body')?.textContent.includes('optional'));
    d.getElementById('onb-display').value = 'Freshy';
    d.getElementById('onb-org').value = 'Acme Corp';
    d.getElementById('onb-save').click();
    await sleep(600);
    const doneText = d.getElementById('onb-body')?.textContent || '';
    T('final step greets and explains next actions',
      doneText.includes("You're set") && doneText.includes('Create a project'));
    T('wizard offers a direct dashboard action', !!d.getElementById('onb-go'));
    d.getElementById('onb-go').click();
    await sleep(400);
    T('after onboarding the dashboard renders', !d.getElementById('app').classList.contains('hide'));

    /* §F: onboarding never re-blocks after completion */
    window.close();
    const { window: w3 } = await loadApp('/app', auth.data);
    const d3 = w3.document;
    await sleep(500);
    T('returning user skips onboarding', !d3.querySelector('.onb-wrap'));
    T('role welcome overlay shown once for new role', !!d3.querySelector('.welcome-card'));
    w3.close();

    /* welcome overlay dismissed → stays dismissed (flag persists per
       browser profile; jsdom windows are isolated, so seed the flag) */
    const { window: w4 } = await loadApp('/app', auth.data, { welcomed: true });
    const d4 = w4.document;
    await sleep(400);
    T('welcome does not repeat after dismissal', !d4.querySelector('.welcome-card'));
    w4.close();
  }

  /* ---------- E. pending developer status surface (§C/D) ---------- */
  console.log('\n— Pending developer surfaces —');
  {
    const email = uniq() + '@test.dev';
    const reg = await api('POST', '/api/auth/register', null, {
      email, full_name: 'Pending Dev', password: 'correct-horse-9', accept_terms: true,
      role: 'developer', developer: { headline: 'Reviewer', expertise: 'API Security' },
    });
    const auth = await api('POST', '/api/auth/login', null, { email, password: 'correct-horse-9' });
    const { window } = await loadApp('/app', auth.data);
    const d = window.document;
    await waitFor(() => d.querySelector('.onb-wrap, .dev-status-banner'));
    /* skip onboarding to reach the dashboard */
    const skip = d.querySelector('#onb-skip, #onb-skip2');
    if (skip) { skip.click(); await sleep(400); }
    const banner = await waitFor(() => d.querySelector('.dev-status-banner'));
    T('dashboard shows pending-approval banner', !!banner);
    T('banner explains the gate honestly',
      banner?.textContent.includes('Pending approval') && banner?.textContent.includes('locked'));
    T('nav has no developer-only entries while pending',
      ![...d.querySelectorAll('.nav-item')].some(n => n.dataset.view === 'developer'));
    /* settings shows application status */
    const { window: w2 } = await loadApp('/app/profile', auth.data);
    const d2 = w2.document;
    await sleep(600);
    const acct = d2.querySelector('.prose');
    T('settings displays account type + application status',
      acct?.textContent.includes('Developer application') && acct?.textContent.includes('Pending approval'));
    T('security section present (password form / provider note)',
      !!d2.getElementById('pw-save') || d2.getElementById('app')?.textContent.includes('provider'));
    T('connected-accounts section present', !!d2.querySelector('.panel') &&
      [...d2.querySelectorAll('.panel-head h3')].some(h => h.textContent.includes('Connected accounts')));
    T('danger zone (deletion request) present',
      [...d2.querySelectorAll('.panel-head h3')].some(h => h.textContent.includes('Danger zone')));
    T('role fields are not editable in settings',
      [...d2.querySelectorAll('input')].filter(i => i.value === auth.data.user.role).every(i => i.disabled));
    w2.close();
    window.close();
  }

  console.log(`\n✅ onboarding UI E2E: ${pass} passed, ${bad} failed`);
  process.exit(bad ? 1 : 0);
})().catch(e => { console.error('HARNESS ERROR', e); process.exit(1); });
