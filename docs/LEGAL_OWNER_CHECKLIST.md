# Legal owner configuration checklist

Missing operator/legal information for the Terms of Service (`/terms`) and
Privacy Policy (`/privacy`). The same checklist is displayed at the top of
both legal pages. Nothing below was invented in the page text — each item
must be supplied/confirmed by the owner (and, where marked, by qualified
legal counsel) before public launch.

- [ ] **Registered legal entity name** of the operator — replace the generic "operator of AegisReview AI" references in Terms §11 and Privacy §1.
- [ ] **Monitored contact / privacy email address** — publish in Terms §17, Privacy §13/§17 and both page footers (currently: in-app support channel only).
- [ ] **Postal address** for legal notices — publish alongside the contact email.
- [ ] **Backup retention period** — confirm the actual Supabase/Vercel backup schedule for the production project, then publish the period in Terms §12 and Privacy §12 (currently hedged to provider schedules).
- [ ] **Liability cap for no-fee accounts** — counsel to confirm Terms §15 wording ("amounts paid in the preceding twelve months" = zero for free accounts) and any jurisdiction-specific carve-outs.
- [ ] **Applicable privacy regimes** (GDPR, CCPA/CPRA, DPDP, …) — confirm which apply, publish the request-response deadlines and process in Privacy §13, and align the consent/renewal UX if counsel requires it.
- [ ] **Governing-law jurisdiction clause** — add to the Terms on counsel's advice (currently absent by design; not invented).
- [ ] **Minimum-age threshold** — confirm the under-16 statement (Privacy §15) against target markets (e.g. 13 vs 16 by jurisdiction).
- [ ] **Document version decision** — legal review to confirm whether the 2026-12-27 corrections warrant bumping TERMS_VERSION/PRIVACY_VERSION from 1.0 in `aegis/legal.py` (a bump triggers renewed-acceptance prompts for existing users via the implemented consent gate).
- [ ] **DPA / subprocessor list** — if enterprise customers are targeted, publish subprocessors (Supabase, Vercel, email provider, AI providers) and a DPA contact process.

Related: `docs/LEGAL_REVIEW_REPORT.md` (claim-by-claim verification), `docs/LEGAL_DOCUMENTS_IMPLEMENTATION.md` (original implementation notes).
