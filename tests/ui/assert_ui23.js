/* UI-feedback 23-change verification — real pages + real landing.js in jsdom. */
const { JSDOM } = require('jsdom');
const BASE = process.env.BASE || "http://127.0.0.1:8123";
const nodeFetch = globalThis.fetch;
let bad = 0;
const T = (id, label, cond, extra = '') => {
  console.log(`${cond ? '  PASS' : '  FAIL'} [C${id}] ${label}${extra ? '  ' + extra : ''}`);
  if (!cond) bad++;
};

function makeCtxStub() {
  const noop = () => {};
  const grad = { addColorStop: noop };
  return {
    canvas: null, fillStyle: '', strokeStyle: '', lineWidth: 1, globalAlpha: 1,
    lineCap: 'butt', globalCompositeOperation: 'source-over',
    setTransform: noop, clearRect: noop, fillRect: noop, strokeRect: noop,
    beginPath: noop, moveTo: noop, lineTo: noop, stroke: noop, fill: noop,
    arc: noop, rect: noop, closePath: noop, save: noop, restore: noop,
    createRadialGradient: () => grad, createLinearGradient: () => grad,
  };
}

async function load(path) {
  const html = await (await nodeFetch(BASE + path)).text();
  const dom = new JSDOM(html, {
    url: BASE + path, runScripts: 'dangerously', resources: 'usable', pretendToBeVisual: true,
    beforeParse(w) {
      w.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {} });
      w.scrollTo = () => {};
      w.HTMLCanvasElement.prototype.getContext = () => makeCtxStub();
    },
  });
  const { window } = dom;
  window.fetch = (u, o) => nodeFetch(String(u).startsWith('http') ? u : BASE + u, o);
  window.FormData = globalThis.FormData;
  window.AbortController = globalThis.AbortController;
  await new Promise(r => window.addEventListener('load', r));
  await new Promise(r => setTimeout(r, 1500));
  return window;
}

(async () => {
  const cssLanding = await (await nodeFetch(BASE + '/static/css/landing.css')).text();
  const cssTokens = await (await nodeFetch(BASE + '/static/css/tokens.css')).text();

  console.log('\n— Landing page (/) —');
  const w = await load('/');
  const d = w.document;

  // C12 — hero headline
  const h1 = d.getElementById('hero-headline');
  const want = 'Understand Your Code. Discover Security Risks. Fix Them With Confidence.';
  T(12, 'hero headline corrected (text)', h1 && h1.textContent.trim().includes(want));
  T(12, 'hero headline aria-label matches', h1 && h1.getAttribute('aria-label') === want);

  // C1 — landing description
  const sub = d.querySelector('.l-hero .l-sub');
  T(1, 'hero description mentions AI-assisted reviews + developer guidance',
    /AI-assisted security reviews/.test(sub.textContent) && /real developer guidance/.test(sub.textContent));

  // C18 — secondary CTA affordance
  const ghost = Array.from(d.querySelectorAll('.l-cta .l-btn.ghost')).find(a => /Explore Developer API/.test(a.textContent));
  T(18, 'secondary CTA carries an arrow icon', !!ghost && !!ghost.querySelector('svg'));

  // C14 — deterministic scanning explanation
  const engineBand = d.querySelector('#engine .band-grid p');
  T(14, 'deterministic verdict stated', /same deterministic pipeline/.test(engineBand.textContent) && /predictable, zero-hallucination report/.test(engineBand.textContent));
  T(14, 'AI suggestions scoped to own key + labelled', /own provider key/.test(engineBand.textContent) && /unverified/.test(engineBand.textContent));
  T(14, 'human verification named as a separate layer', /human developer verification/.test(engineBand.textContent) && /separate review layer/.test(engineBand.textContent));

  // C2 — four-step process description
  const wfBand = d.querySelector('#workflow .band-grid p');
  T(2, 'four-step description: live execution framing', /Four steps running live on the server/.test(wfBand.textContent) && /scanned in-process/.test(wfBand.textContent));
  T(2, 'four-step description: retention matches the FAQ claim', /only scan metadata and findings are retained/.test(wfBand.textContent));
  T(2, 'four-step description no longer claims "only metadata is retained"', !/only\s*metadata\s*is\s*retained/.test(wfBand.textContent));

  // C13 — nav rename
  const nav = d.getElementById('l-links');
  T(13, 'nav shows Benchmarks → #stats', !!nav.querySelector('a[href="#stats"]') && nav.querySelector('a[href="#stats"]').textContent.trim() === 'Benchmarks');
  T(13, 'no "Numbers" nav item remains', !/Numbers/.test(nav.textContent));

  // C6 + C7 — metrics heading + registry description
  const statsHead = d.querySelector('#stats .band-grid h2');
  T(6, 'metrics heading is Verified scanner capabilities', /Verified scanner capabilities/i.test(statsHead.textContent));
  const statsDesc = d.querySelector('#stats .band-grid p');
  T(7, 'registry description grounded', /registry values ship directly with the scanner/.test(statsDesc.textContent) && /verified\s+against our active rule catalog/.test(statsDesc.textContent));

  // C3 — FAQ heading
  const faqH2 = d.querySelector('#faq .band-grid h2');
  T(3, 'FAQ heading corrected', faqH2 && faqH2.textContent.trim() === 'Frequently asked questions.');

  // C15 — duplicate/discontinuous section index removed
  const faqEyebrow = d.querySelector('#faq .band-eyebrow');
  T(15, 'FAQ band has no numeric section index', faqEyebrow && !faqEyebrow.querySelector('span'));
  const numbered = Array.from(d.querySelectorAll('.band-eyebrow span')).map(x => x.textContent);
  T(15, 'remaining numeric indexes are unique (01–03) — stats index removed', numbered.filter(x => /^\d\d$/.test(x)).length === 3 &&
      new Set(numbered.filter(x => /^\d\d$/.test(x))).size === 3, numbered.join(','));

  // C1 — stats band no longer carries a numeric section index (no duplicate '04')
  const statsEyebrow = d.querySelector('#stats .band-eyebrow');
  T(1, 'stats band eyebrow has no numeric index', statsEyebrow && !statsEyebrow.querySelector('span') &&
    statsEyebrow.textContent.includes('Engine, in numbers'));
  T(11, 'no "04" numeral outside legitimate step markers',
    Array.from(d.querySelectorAll('.band-eyebrow span')).every(x => !/^0?4$/.test(x.textContent) || !/^\d\d$/.test(x.textContent)) ||
    !Array.from(d.querySelectorAll('.band-eyebrow span')).some(x => x.textContent === '04'));

  // — 16-change round additions —
  const detectP = d.querySelector('#detection .band-grid p');
  T(5, 'em dash replaced with comma (data flow, not pattern-matched)',
    /against the actual data flow, not pattern-matched alone/.test(detectP.textContent) &&
    !/data flow — not/.test(detectP.textContent));
  const faqIntro = d.querySelector('#faq .band-grid p');
  T(7, 'FAQ intro rewritten, link preserved', /Read our/.test(faqIntro.textContent) &&
    /for full details/.test(faqIntro.textContent) && !/Full detail lives in the/.test(faqIntro.textContent) &&
    !!faqIntro.querySelector('a[href="/security-guide"]'));
  T(3, 'secondary CTA has translucent fill + crisp light border (CSS)',
    /\.l-hero \.l-btn\.ghost \{[^}]*rgba\(255, 255, 255, 0\.08\)/s.test(cssLanding) &&
    /\.l-hero \.l-btn\.ghost \{[^}]*rgba\(255, 255, 255, \.38\)/s.test(cssLanding));
  const priceIntro = d.querySelector('#pricing .band-head p:last-of-type');
  T(12, 'pricing intro: billed separately + contact to activate',
    /billed separately with dedicated keys/.test(priceIntro.textContent) &&
    /Contact our team to activate an API plan/.test(priceIntro.textContent) &&
    !/configured per deployment/.test(priceIntro.textContent));
  T(14, 'enterprise callout directs to sales', /Contact sales to get started/.test(d.body.textContent) &&
    !/Talk to us/.test(d.body.textContent));

  // C16 — sample-output card alignment
  const exCard = d.querySelector('#examples .l-feat');
  T(16, 'sample-output cards exist', !!exCard);
  T(16, 'flex-column + space-between rule present in stylesheet',
    /#examples \.l-feat \{ display: flex; flex-direction: column; justify-content: space-between/.test(cssLanding));

  // C17 — hero words never split
  const words = h1 ? Array.from(h1.querySelectorAll('.word')) : [];
  T(17, 'headline split into word wrappers', words.length === 10, words.length + ' words');
  T(17, 'each word span holds only its own characters (no stray spaces)',
    words.every(x => !/\s/.test(x.textContent)));
  T(17, 'word spans joined by real spaces reproduce the headline',
    words.map(x => x.textContent).join(' ') === want);
  T(17, '.word rule is unbreakable in stylesheet', /\.word \{ display: inline-block; white-space: nowrap/.test(cssTokens));

  // C19 — pricing card action buttons
  const priceCards = Array.from(d.querySelectorAll('#pricing .x-price'));
  T(19, 'all four pricing cards have an action button', priceCards.length === 4 && priceCards.every(c => c.querySelector('a.x-price-cta')));
  const hrefs = priceCards.map(c => c.querySelector('a.x-price-cta').getAttribute('href'));
  T(19, 'self-serve cards → registration, sales cards → /contact',
    JSON.stringify(hrefs) === JSON.stringify(['/app?mode=register', '/app?mode=register', '/contact', '/contact']), hrefs.join(' | '));

  // C10 — pricing placeholder replaced
  T(10, 'no "Configured per deployment" placeholder remains', !d.body.textContent.includes('Configured per deployment'));
  T(10, 'cards show Custom pricing', (d.body.textContent.match(/Custom pricing/g) || []).length === 4);

  // C5 — pricing CTA clarified
  const cta = Array.from(d.querySelectorAll('#pricing a')).find(a => /View API pricing and plans/.test(a.textContent));
  T(5, 'pricing CTA clarified + destination kept', !!cta && cta.getAttribute('href') === '/api#pricing');

  // C20 — leading icons on the three pipeline cards
  const pipes = Array.from(d.querySelectorAll('#integrations .l-feat'));
  T(20, 'all three pipeline cards have a leading icon', pipes.length === 3 && pipes.every(c => {
    const svg = c.querySelector('svg.lf-ico');
    return svg && c.firstElementChild === svg;
  }));

  // C21 — footer columns
  const cols = Array.from(d.querySelectorAll('.l-foot-links .l-foot-col'));
  const heads = cols.map(c => c.querySelector('.l-foot-head').textContent.trim());
  T(21, 'footer organised into 4 categorized columns', cols.length === 4 &&
    JSON.stringify(heads) === JSON.stringify(['Product', 'Developers', 'Company', 'Legal']), heads.join(' / '));
  const allLinks = cols.flatMap(c => Array.from(c.querySelectorAll('a')).map(a => a.getAttribute('href')));
  T(21, 'every original footer destination still present',
    ['/app', '/features', '/how-it-works', '/api', '/documentation', '/docs', '/security-guide',
     'https://github.com/Eagle-AS0/aegisreview-ai', '/about', '/contact', '/trust',
     '/terms', '/privacy'].every(h => allLinks.includes(h)),
    allLinks.length + ' links');
  T(21, 'column layout CSS present', /\.l-foot-links \{[^}]*display: grid/s.test(cssLanding) && /grid-template-columns: repeat\(3/.test(cssLanding));

  // C22 — chart band ↔ list row sync (live, real landing.js)
  const rows = Array.from(d.querySelectorAll('.detect-list li[data-band]'));
  T(22, '8 list rows carry band data', rows.length === 8);
  await new Promise(r => setTimeout(r, 2500));   // let the rAF sweep move the band
  const active = d.querySelectorAll('.detect-list li.active');
  T(22, 'exactly one list row highlighted', active.length === 1);
  const caption = d.querySelector('.spectrum-caption').textContent.toLowerCase();
  T(22, 'caption names the highlighted row\'s band + CWE',
    active.length === 1 && caption.includes(active[0].getAttribute('data-band').toLowerCase()) &&
    caption.includes(active[0].getAttribute('data-cwe').toLowerCase()), caption);
  T(22, 'highlight CSS present', /\.detect-list li\.active/.test(cssLanding));
  // advance the sweep further → the highlighted row must move
  await new Promise(r => setTimeout(r, 6000));
  const active2 = d.querySelector('.detect-list li.active');
  T(22, 'highlight follows the sweeping band over time',
    active2 && (active2.getAttribute('data-band') !== (active[0] || active2).getAttribute('data-band') ||
                caption !== d.querySelector('.spectrum-caption').textContent.toLowerCase()),
    'now: ' + active2.getAttribute('data-band'));

  // C23 — chart card spacing
  T(23, 'chart card bottom padding added', /\.spectrum \{ padding-bottom: 34px/.test(cssLanding));

  // no console errors during all of this
  console.log('\n— API page (/api) —');
  const w2 = await load('/api');
  const t2 = w2.document.body.textContent;
  T(9, 'plan access + activation clarified', /Starter access immediately/.test(t2) && /activated by the deployment administrator/.test(t2));
  T(10, 'api page: placeholder replaced (4× Custom pricing)', !t2.includes('Configured per deployment') && (t2.match(/Custom pricing/g) || []).length === 4);
  T(11, 'contact-sales wording improved', (t2.match(/Contact sales for pricing/g) || []).length === 2 && !t2.includes('>Contact Sales<'));

  console.log('\n— Security guide (/security-guide) —');
  const w3 = await load('/security-guide');
  const sub3 = w3.document.querySelector('.l-page-head .l-sub');
  T(4, 'guide description improved', /OWASP Top 10/.test(sub3.textContent) && /checklist/.test(sub3.textContent));

  console.log('\n— How it works (/how-it-works) —');
  const w4 = await load('/how-it-works');
  const t4 = w4.document.body.textContent;
  T(8, 'pipeline stages relabelled (no bare 1.–4. headings)', !/1\. Parse/.test(t4) && /Stage 1 · Parse/.test(t4) && /Stage 4 · Score/.test(t4));
  T(8, 'product steps still numbered 1–4 once', (t4.match(/\b[1-4]\b/) || []).length > 0 &&
    w4.document.querySelectorAll('.l-how li span').length === 4);

  console.log('\n' + (bad === 0 ? '✅ ALL 23 UI-FEEDBACK CHANGES VERIFIED' : '❌ ' + bad + ' CHECKS FAILED'));
  process.exit(bad ? 1 : 0);
})().catch(e => { console.error('ERROR', e); process.exit(1); });
