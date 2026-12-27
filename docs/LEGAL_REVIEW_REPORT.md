# Legal Review Report — Terms of Service & Privacy Policy (2026-12-27)

Scope: review and correction of the existing legal pages (`aegis/static/terms.html`,
`aegis/static/privacy.html`, served at `/terms` and `/privacy`) against the actual
backend implementation. Nothing was rebuilt from scratch; structure, design system
(`tokens.css`/`legal.css`), routes, and the consent machinery were preserved.

## Defects found and corrected

### 1. Terms table of contents rendered raw Python tuples (critical)
Each TOC entry contained a literal tuple repr — `('Acceptance of Terms', '<p>…full section HTML…</p>')` — because the TOC was generated from `(title, html)` pairs and the pair itself was interpolated instead of the title. Result: unreadable TOC and every section's body duplicated in the DOM.
**Fix:** TOC rebuilt with plain section titles (`aegis/static/terms.html`). Regression-tested by `tests/test_legal_pages.py` (TOC titles == headings, no tuple markers, no leaked `<p>` in TOC, each section id occurs once, body sentences occur once).

### 2. Duplicated Terms content (critical)
Direct consequence of #1: the full text of every section appeared twice (once inside the broken TOC anchor, once in the body). **Fix:** same TOC rebuild; verified by count assertions in tests.

### 3. TOC anchor integrity
Ids `s1…s17` (Terms) and `s1…s17` (Privacy) already matched their TOC hrefs; now locked in by `test_legal_anchor_targets_exist`. Anchor scrolling under the sticky header relies on the existing `scroll-margin-top` (kept; adjusted for mobile header height).

### 4. Unresolved placeholders removed
Removed all bracketed filler (`[legal entity name …]`, `[contact email …]`, `[business address …]`, `[retention period …]`, `[SLA …]`, `[or zero if the Service is free …]`, `[backup/retention window …]`, `[GDPR/CCPA process …]`). No business details were invented: missing operator information is now surfaced in a clearly visible **"Before public launch — owner configuration checklist"** box on both pages (mirrored in `docs/LEGAL_OWNER_CHECKLIST.md`). Pages have zero `owner to provide` strings (test-enforced).

### 5. Consent wording (registration vs. sign-in)
- Terms §1 previously equated *signing in* with acceptance. Rewritten to match the real model: **registration** requires explicit acceptance (checkbox at signup + server-side enforcement, HTTP 422 without `accept_terms`, recorded with document versions + timestamp in `consent_records`); **signing in is never blocked** by consent status (`test_existing_users_not_blocked`); updated versions may be presented for renewed acceptance (onboarding gate + `POST /api/auth/consent`, implemented in `aegis/static/js/app.js`).
- Auth card line now reads: "By continuing, you agree to our Terms of Service and Privacy Policy. New accounts must tick the consent checkbox above; existing accounts simply sign in." No authentication behaviour was changed.

### 6. Cross-linking and navigation
Terms §1/§3/§12 already linked to `/privacy`; Privacy now links back to `/terms` in §1 (previously footer-only). Landing footer gained a **Legal** column (Terms / Privacy). Both legal URLs added to `sitemap.xml`. Direct URL access and refresh verified (`/terms`, `/privacy` are exact routes, not SPA fallbacks).

### 7. Responsive layout
`legal.css`: mobile TOC is now a compact scrollable box (max-height) instead of 17 always-expanded items pushing content down; header/footer padding tightened on small screens; long URLs/code wrap. Desktop sticky-TOC layout and design tokens unchanged.

## Security-claim verification (backend ground truth)

| # | Claim in legal text | Actual implementation | Disposition |
|---|---|---|---|
| 1 | API keys encrypted at rest (Fernet) | `aegis/crypto.py`: Fernet (AES-128-CBC + HMAC-SHA256); key from `USER_KEY_ENCRYPTION_KEY`, else HKDF-SHA256-derived from env `SECRET_KEY`; **if neither is set, writes are refused (503)** — no plaintext fallback | Accurate; fail-closed behaviour now stated explicitly |
| 2 | Keys never returned in readable form | `GET /api/ai-provider/config` returns only `key_mask`/`key_tail` via field-by-field `public_config()` (`aegis/byok.py`); no endpoint returns key material | Accurate; reworded to "only a masked hint (…) is ever shown" |
| 3 | Keys decrypted only to call the chosen provider | Decryption inside AI-review/connection-test request handling only | Accurate |
| 4 | Removing a key deletes stored material | `DELETE /api/ai-provider/config` deletes the stored config row (204) | Accurate |
| 5 | ZIP extracts are transient and discarded | `POST /api/scans/upload`: `tempfile.mkdtemp` + extraction guards (size/file-count/zip-slip/symlink), analysis, `finally: shutil.rmtree`. Repo fetch (`aegis/repofetch.py`) cleans up temp tree incl. `.git` | Accurate |
| 6 | "Stores analysis results and metadata, not your extracted source tree" | Tree discarded ✓ — **but each `Finding` persists `code` = the flagged line (≤200 chars) plus evidence lines** (`aegis/engine/analyzer.py`, `aegis/db.py` `Finding.code`/`evidence_json`); `ProjectFile` persists name/size/language metadata | **Was incomplete → amended** in Terms §6/§12 and Privacy §2/§4 to disclose flagged-line + evidence + metadata retention explicitly |
| 7 | AI receives sanitized context, not full source | `aegis/ai.py build_payload`: finding metadata + redacted snippets (≤400 chars; credential-finding snippets withheld; secret assignments masked). Per-review consent enforced server-side (`payload.consent`, 400 otherwise) + UI checkbox | Accurate; specificity added (redaction + consent now documented) |
| 8 | "Providers such as Google…" (old Terms §5) | Registry: OpenAI, OpenRouter, Groq, Mistral AI, Together AI, Custom (OpenAI-compatible) — **no Google provider** | **Wrong → corrected** to the actual provider list |
| 9 | "deterministic rules (currently 53)" | Rule count is dynamic (health reports it live) | **Dropped the hard count** to avoid a silently rotting claim |
| 10 | Reports "stored in the database" | `reports` table stores report *records* (title/format/timestamps); PDF/HTML files are generated on demand and returned as bytes | **Amended** (records stored; files generated on demand) |
| 11 | Project deletion removes scans/findings | FK `ON DELETE CASCADE` + `delete-orphan` cascades; `DELETE /api/projects/{id}` | Accurate |
| 12 | Account deletion = reviewed ticket workflow | `POST` deletion request creates `account_deletion` support ticket; admin `DELETE /api/admin/users/{id}` removes account + owned rows (findings, files, recommendations, …) with safeguards | Accurate |
| 13 | bcrypt passwords; hashed single-use reset tokens; session epoch | Verified in `aegis/security.py`, `aegis/db.py` | Accurate |
| 14 | Google sign-in stores stable id + verified email only | `aegis/api/oauth.py` (GIS + code/PKCE flows) | Accurate |
| 15 | No analytics/ad trackers; tokens in local/session storage by remember-me; short-lived HttpOnly OAuth state cookies | Verified in `aegis/static/js/api.js`, `aegis/api/oauth.py` | Accurate |
| 16 | RLS enabled + server-side ownership checks | RLS enabled on all public tables (migrations + `init_db` enforcement); every endpoint scopes by owner in app code. Note: the app connects with its own DB role, so RLS is defence-in-depth, not the primary boundary | Accurate as worded ("additionally scoped … in server-side application code") |

## Clauses reviewed (requirement 8)

- **Liability (Terms §15):** structure retained; placeholder bracket removed. The cap ("amounts paid in the preceding twelve months") is now to be confirmed by counsel, especially its effect for no-fee accounts — tracked in the owner checklist, not silently assumed.
- **Intellectual property (Terms §11):** user-content licence limited to processing to provide the requested analysis (matches implementation: content is used only to scan/report/share with the user's chosen AI provider under consent). Operator-entity placeholder replaced with generic operator wording + checklist item.
- **Third-party AI (Terms §5, Privacy §10–§11):** rewritten to the verified behaviour (BYOK only, named providers, redaction, per-review consent, unverified labelling, no platform-key fallback).
- **Retention & deletion (Terms §12, Privacy §12–§13):** aligned to verified flows (temp payloads deleted; findings incl. flagged lines retained until project/scan/account deletion; account deletion via reviewed ticket + admin removal; backups hedged to provider schedules pending owner confirmation).

## Remaining owner / legal-review requirements

See `docs/LEGAL_OWNER_CHECKLIST.md`. Headlines: legal entity name; monitored contact email + postal address; backup retention period; liability-cap confirmation for free accounts; applicable privacy regimes + response deadlines; governing-law clause; minimum-age confirmation. **Versions remain 1.0** pending legal review's decision on whether the corrections warrant a version bump (a bump flips stored consent to `accepted:false` and triggers the renewal prompt).

## Verification evidence

- `tests/test_legal_pages.py` (new, 4 tests) + updated `tests/test_legal_consent.py`: TOC integrity, single-occurrence sections, placeholder absence, cross-links, sitemap/landing presence, anchor resolution — **pass**.
- Full pytest suite on the merged tree — see PR CI.
- Browser-level smoke (jsdom against live server): `/terms` and `/privacy` render titles-only TOC, correct anchor navigation, no console errors (see test report).
- Staging DB parity: legal-consent migration `20261227120000` applied to `ikmopfgsmifnsycpbtfe` (16/16); `supabase/bootstrap_prod_koidve.sql` regenerated for 16 migrations.
