const { JSDOM, VirtualConsole } = require('jsdom');
const BASE = process.env.BASE || "http://127.0.0.1:8123";
const nodeFetch = globalThis.fetch;
(async () => {
  let errors = [];
  for (const path of ['/', '/api', '/security-guide', '/how-it-works', '/features', '/demo']) {
    const html = await (await nodeFetch(BASE + path)).text();
    const vc = new VirtualConsole();
    vc.on('jsdomError', e => { if (!/Could not load link|fonts\.googleapis/.test(e.message)) errors.push(path + ': ' + e.message); });
    vc.on('error', (...a) => errors.push(path + ' console.error: ' + a.join(' ')));
    const dom = new JSDOM(html, {
      url: BASE + path, runScripts: 'dangerously', resources: 'usable', pretendToBeVisual: true,
      virtualConsole: vc,
      beforeParse(w) {
        w.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
        w.scrollTo = () => {};
        const noop = () => {}; const grad = { addColorStop: noop };
        w.HTMLCanvasElement.prototype.getContext = () => ({
          setTransform: noop, clearRect: noop, fillRect: noop, strokeRect: noop, beginPath: noop,
          moveTo: noop, lineTo: noop, stroke: noop, fill: noop, arc: noop, rect: noop, closePath: noop,
          save: noop, restore: noop, createRadialGradient: () => grad, createLinearGradient: () => grad,
          fillStyle: '', strokeStyle: '', lineWidth: 1, globalAlpha: 1, lineCap: 'butt', globalCompositeOperation: 'source-over',
        });
      },
    });
    const { window } = dom;
    window.fetch = (u, o) => nodeFetch(String(u).startsWith('http') ? u : BASE + u, o);
    await new Promise(r => window.addEventListener('load', r));
    await new Promise(r => setTimeout(r, 1200));
    window.close();
  }
  if (errors.length) { console.log('CONSOLE ERRORS:'); errors.forEach(e => console.log('  ' + e)); process.exit(1); }
  console.log('✅ no console/jsdom errors on /, /api, /security-guide, /how-it-works, /features, /demo');
  process.exit(0);
})().catch(e => { console.error('ERROR', e); process.exit(1); });
