/* Google button visibility regression (2026-12-27 mandate):
   the Continue-with-Google button must be visible on BOTH the login and
   signup screens, inside the auth card, whether or not the deployment has
   Google credentials configured. Unconfigured → an honest, visible error
   on click (never hidden, never a fake success, never raw JSON). Runs
   against the CI backend, which boots WITHOUT Google credentials. */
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
    beginPath: noop, moveTo: noop, lineTo: noop,
    arc: noop, rect: noop, closePath: noop, save: noop, restore: noop,
    createRadialGradient: () => grad, createLinearGradient: () => grad,
  };
}

async function loadApp(path, settleMs = 3000) {
  const vc = new VirtualConsole();
  const jsErrors = [];
  vc.on('jsdomError', e => { if (!/Could not load link|fonts\.googleapis|accounts\.google\.com|navigation|Not implemented/.test(e.message)) jsErrors.push(e.message); });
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

const googleBtn = (d) => d.querySelector('.oauth-btn[data-provider="google"]');
const visible = (el) => !!el && !el.classList.contains('hide') &&
  !d_hidden(el);
const d_hidden = (el) => {
  let n = el;
  while (n) { if (n.classList && n.classList.contains('hide')) return true; n = n.parentElement; }
  return false;
};

(async () => {
  console.log('\n— Google button (login + signup, unconfigured deployment) —');
  const prov = await (await nodeFetch(BASE + '/api/auth/oauth/providers')).json();
  T('backend reports google unconfigured in this environment', prov.google === false,
    JSON.stringify(prov));

  {
    const { window: w, jsErrors } = await loadApp('/app');
    const d = w.document;
    const btn = googleBtn(d);
    T('Google button exists in the auth card', !!btn);
    T('Google button VISIBLE on login screen even when unconfigured', visible(btn));
    T('Google button carries official G logo + label',
      !!btn && !!btn.querySelector('svg') && btn.textContent.includes('Continue with Google'));
    T('Google button is an accessible, enabled button',
      !!btn && btn.getAttribute('aria-label') === 'Continue with Google' && btn.disabled === false);
    T('oauth block visible with divider', visible(d.getElementById('oauth-block')));

    // switch to signup mode — button must remain visible there too
    d.getElementById('auth-switch-link').click();
    await new Promise(r => setTimeout(r, 300));
    T('Google button still VISIBLE on signup screen', visible(googleBtn(d)));
    T('terms consent checkbox visible on signup',
      visible(d.getElementById('terms-field')));

    // click while unconfigured → clear error, no navigation, no fake success
    googleBtn(d).click();
    await new Promise(r => setTimeout(r, 300));
    const errBox = d.getElementById('auth-error');
    T('unconfigured click shows a clear error (no fake success)',
      !!errBox && errBox.classList.contains('show') && /not configured/i.test(errBox.textContent),
      errBox ? errBox.textContent.slice(0, 90) : 'no error box');
    T('still on the auth screen after unconfigured click (no navigation)',
      (w.location.pathname || '').startsWith('/app') && !d.querySelector('#app:not(.hide)'));
    T('no js errors', jsErrors.length === 0, jsErrors.slice(0, 3).join(' | '));
    w.close();
  }

  {
    // /auth/callback alias serves the SPA shell (exchange-code landing)
    const { window: w, jsErrors } = await loadApp('/auth/callback');
    const d = w.document;
    T('/auth/callback renders the auth screen', !!d.querySelector('#auth-title'));
    T('/auth/callback: Google button visible', visible(googleBtn(d)));
    T('/auth/callback: no js errors', jsErrors.length === 0, jsErrors.slice(0, 3).join(' | '));
    w.close();
  }

  console.log(`\n${bad === 0 ? '✅' : '❌'} google button: ${pass} passed, ${bad} failed`);
  process.exit(bad ? 1 : 0);
})().catch(e => { console.error('ERR', e); process.exit(2); });
