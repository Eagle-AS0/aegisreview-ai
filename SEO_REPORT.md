# SEO Report — AegisReview AI

Site: https://aegisreview-ai.vercel.app/
Date: 2026-12-15 · Branch: `pdf-requirements-implementation`
Scope: full technical + on-page SEO implementation on the existing architecture
(auth, dashboards, APIs and database untouched — verified by the full test matrix).

---

## 1. Initial SEO audit

Inspected the live site and the repository (`aegis/static/landing.html`,
`aegis/static/index.html`, `vercel.json`, FastAPI routes in
`aegis/api/app.py`).

| Area | Finding |
| --- | --- |
| Titles | Landing had a title; no other public pages existed |
| Meta descriptions | Landing only; app shell had one but was indexable |
| Heading structure | Landing sound: one H1, ordered H2/H3; no issues found |
| Image alt text | No `<img>` elements on the landing (inline SVG + CSS visuals); favicon is an inline SVG data-URI — no missing alts found |
| Internal links | All anchors resolved (`#vulnerabilities`, `#workflow`, `#features`, `#languages`, `#faq`); footer `/docs` → 200; GitHub link valid |
| Duplicate content | None (single public page), but new pages risked duplicates under `/static/` — avoided by design |
| Canonical URLs | **Missing on every page** |
| Open Graph / Twitter | Partial (title/description/type only on landing; no url, image, site_name, card) |
| Structured data | **None** |
| robots.txt | **404** |
| sitemap.xml | **404** |
| Private-page indexing | `/app`, `/app/*`, `/docs`, `/redoc`, `/openapi.json` were all **indexable** (no meta robots, no header) |
| Mobile SEO | Viewport OK; **12 px horizontal overflow on the landing at 390 px** (pre-existing: `.l-diff-card[data-reveal="right"]` entrance transform) |
| Crawlability | Public assets served under `/static/**` and reachable; no blocks existed (nothing to un-block) |
| HTTPS | Vercel auto-TLS (verified `https://` serves; canonicals point to the `https` origin) |
| Performance | Lean already: landing.js 7.8 KB (end of body), CSS 44 KB total, Google Fonts preconnected + `display=swap`, no content images |

## 2. Problems discovered (summary)

1. No `robots.txt`, no `sitemap.xml`.
2. No canonical tags anywhere; OG/Twitter incomplete.
3. Authenticated app shell, API docs and OpenAPI schema were indexable.
4. No structured data.
5. Single public page — no crawlable content for product/search terms.
6. Landing meta description over-length (196 chars) and title missing the
   primary keyword phrasing (SAST / source code security analysis).
7. Mobile horizontal scroll (12 px) on the landing.
8. `vercel.json` function bundle would not have included a new `aegis/pages/`
   directory (caught before deploy).

## 3. Changes implemented

**Landing (`aegis/static/landing.html`)**
- New title: `AegisReview AI — Source Code Security Analysis & SAST Scanner` (61 ch)
- New description (147 ch) with natural keyword coverage.
- `robots` meta (`index, follow, max-image-preview:large`), canonical,
  full Open Graph (`url`, `site_name`, `locale`, `image`, `image:alt`),
  Twitter `summary_large_image` card.
- JSON-LD `@graph`: **Organization + WebSite + SoftwareApplication** —
  factual only; explicitly **no** `aggregateRating`, `review`, `offers`,
  awards or fabricated company details.
- New educational section `#sast` ("What is source code security analysis?")
  with real explanatory copy and internal links to the new pages.
- Footer navigation expanded to the new pages.

**Five new public pages** (`aegis/pages/`, served at clean URLs, never under
`/static` so no duplicate URLs exist):

| URL | Title (≤70 ch) | Focus |
| --- | --- | --- |
| `/features` | Features — AI Security Code Review Platform \| AegisReview AI | developer security tools, scanning, CI gate, SARIF |
| `/how-it-works` | How Static Security Analysis Works \| AegisReview AI | SAST pipeline, taint analysis, scoring |
| `/security-guide` | Source Code Security Guide & OWASP Top 10 \| AegisReview AI | vulnerability classes, secure-code checklist |
| `/about` | About AegisReview AI — Static Application Security Testing | product facts, principles |
| `/contact` | Contact AegisReview AI — Support & Feedback | real channels only (GitHub Issues, in-app tickets, API docs) |

Each page: unique title + description, canonical, full OG/Twitter,
BreadcrumbList JSON-LD, exactly one H1, index/follow, shared nav+footer
(same design system — no redesign), internal links between pages and to `/app`.

**Private pages**
- `<meta name="robots" content="noindex, nofollow">` in the app shell
  (works even when Vercel serves it statically).
- `X-Robots-Tag: noindex, nofollow` middleware on `/app*`, `/docs`, `/redoc`,
  `/openapi.json` (defense in depth when served by the function).

**Technical**
- `aegis/pages/robots.txt`: allows `/`, disallows `/app`, `/api/`, `/docs`,
  `/redoc`, `/openapi.json` and one-time code query params; references the
  sitemap; deliberately does **not** block `/static/**`.
- `aegis/pages/sitemap.xml`: six public URLs only, absolute `https` locs,
  lastmod/changefreq/priority.
- FastAPI routes for the five pages + `/robots.txt` + `/sitemap.xml`;
  unknown paths still 404.
- `vercel.json`: `includeFiles` extended to `{aegis/static/**,aegis/pages/**,samples/**}`
  so the function can serve the pages in production.
- Mobile fix: `.landing main { overflow-x: clip }` — clips entrance-transform
  overshoot at the viewport edge; no visible change, sticky/fixed unaffected.

## 4. Keywords targeted

Research intent: developers/security engineers evaluating scanning tools.

| Page | Primary targets |
| --- | --- |
| Home | AI code security scanner, static application security testing (SAST), source code security analysis, vulnerability detection tool |
| /features | AI security code review, developer security tools, CI security gate, SARIF scanner |
| /how-it-works | how static analysis works, SAST tool workflow, taint analysis explained |
| /security-guide | OWASP Top 10 vulnerabilities, secure code analysis, how to find vulnerabilities in source code |
| /about | what is AegisReview AI, static application security testing platform |
| /contact | AegisReview AI contact / support |

Used in titles, H1/H2s and prose naturally; **no keyword stuffing**, no
hidden text, no link schemes, no fabricated claims.

## 5. Technical SEO improvements

- robots.txt + sitemap.xml live and valid (XML parsed in tests).
- Canonicals on every public page; single URL per page (no `/static` mirrors).
- Correct status codes: 200 for all public pages; 404 for unknown paths;
  503-honest for unconfigured OAuth (unchanged).
- HTTPS origin consistent in every canonical/OG/sitemap entry.
- Mobile: zero horizontal overflow on all six pages at 390 px (verified in
  Chromium), burger nav functional, single-column layouts.
- Performance: no new render-blocking resources (pages reuse existing
  `tokens.css` + `landing.css` + `landing.js`); fonts already preconnected
  with `display=swap`; JS <8 KB at end of body; zero console errors.
- Crawlability: internal link graph — every page links home, `/app`,
  and siblings via footer; home links to all pages (prose + footer).

## 6. Pages optimized

`/` (rebuilt head + explainer section), `/features`, `/how-it-works`,
`/security-guide`, `/about`, `/contact` — plus robots.txt, sitemap.xml, and
noindex hardening of `/app`, `/app/*`, `/docs`, `/redoc`, `/openapi.json`.

## 7. Test results (executed, this change)

| Check | Result |
| --- | --- |
| `python3 -m pytest -q` | **224 passed** (209 prior + 15 new in `tests/test_seo.py`) |
| `deploy/e2e.py` | **72 / 72** |
| `deploy/ui_check.py` | **6 / 6, 0 console errors** |
| `deploy/role_smoke.py` | **20 / 20** |
| Browser SEO script (6 pages render, unique titles, one H1 each, CSS applied, all internal links 200, mobile no-overflow ×6, burger, footer/explainer links, app boots, app noindex, 0 console errors) | **ALL GREEN** |

`tests/test_seo.py` covers: 200s, unique titles/descriptions with length
bounds, canonical == path, indexability of public pages, OG/Twitter on every
page, JSON-LD parses + contains no fake ratings/reviews, BreadcrumbList on
subpages, robots.txt contents (and that `/static` is *not* disallowed),
sitemap XML validity + public-only URLs, private-page noindex header + meta,
no user data in sitemap/robots, and a live internal-link crawl.

Evidence screenshots: `/home/user/ui_evidence_seo/` (home, features, how,
guide, about, contact, features-mobile).

## 8. Google Search Console setup (manual steps — NOT yet done)

> Indexing/verification is **not** complete; these are the steps to perform.

1. Open <https://search.google.com/search-console> → **Add property** →
   **URL prefix** → `https://aegisreview-ai.vercel.app/` (URL prefix is the
   simplest for a single Vercel domain).
2. Verify ownership — easiest: **HTML tag** method → copy the `<meta name="google-site-code"…>`
   tag → add it to the `<head>` of `aegis/static/landing.html` (or use the
   DNS record method for `vercel.app` DNS if you own a custom domain).
   Re-run verification.
3. After verification: **Sitemaps** → enter `sitemap.xml` → Submit.
   (Expected: 6 URLs discovered.)
4. Request indexing for key pages: URL Inspection →
   `https://aegisreview-ai.vercel.app/`, `/features`, `/how-it-works`,
   `/security-guide` → *Request indexing* (one at a time; Google also
   discovers the rest via the sitemap + footer links).
5. Monitor: **Pages (indexing)** report — expect public pages "Indexed";
   `/app*` and `/docs` should appear as "Excluded – noindex" (that is
   correct). Check **Core Web Vitals** and **Performance** weekly; watch for
   "Duplicate without user-selected canonical" (would indicate a host/slash
   mismatch — canonicals here are absolute `https://aegisreview-ai.vercel.app/…`).

## 9. Remaining issues & future recommendations

**Blocked on deployment:** production still runs the previous commit; this
SEO work is pushed to `pdf-requirements-implementation` but Vercel deploy
attempts are access-denied (same token issue as the multi-auth work). Until
it deploys, `/robots.txt`, `/sitemap.xml` and the new pages return 404 in
production. Verify after deploy:
`curl -I https://aegisreview-ai.vercel.app/robots.txt` → 200.

**Remaining / future (not done deliberately):**
- Google Search Console verification + sitemap submission (manual, §8).
- Live verification of the three OAuth provider flows (needs real
  credentials — orthogonal to SEO).
- Optional: purpose-made 1200×630 OG image (currently reuses the real
  `login-bg.png` asset — truthful, not ideal dimensions).
- Optional: custom domain (stronger brand signals than `*.vercel.app`) —
  if added, update canonical/OG/sitemap origin in one pass and set the
  Search Console property accordingly.
- Optional: blog/changelog page for long-tail content velocity; internal
  link from the footer when it exists.
- Optional: `preload` for the landing hero region if LCP field data shows
  font-swap delay; no action without field measurements (no Lighthouse
  claims made here).

**Honesty notes:** no ranking positions are promised; no fake reviews,
ratings, awards, addresses or emails were added; the contact page lists
only channels that exist (GitHub Issues, in-app tickets, API docs).
