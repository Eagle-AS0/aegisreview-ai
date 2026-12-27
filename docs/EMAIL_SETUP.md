# Email Delivery Setup — password reset & verification

The forgot-password flow is fully implemented (anti-enumeration request,
single-use hashed 30-min tokens, branded multipart email, session-epoch
kill on reset). What varies per environment is the **transport**. Three
options, in recommendation order:

## Option 1 — Resend HTTP API (recommended for Vercel)

Vercel serverless functions **block raw outbound SMTP ports** — a classic
`SMTP_HOST` setup will fail there. The app therefore supports an HTTP
transport:

1. Create a free account at resend.com → API Keys → create key.
2. Vercel → project → Settings → Environment Variables:
   - `RESEND_API_KEY` = your key (targets: production/preview/development)
   - `RESEND_FROM` = `AegisReview AI <no-reply@yourdomain>` — with an
     unverified domain, Resend only allows the sender `onboarding@resend.dev`
     and delivery to **your own account email** (fine for a first end-to-end
     test); verify your domain (DNS records) for production senders.
3. Redeploy. `POST /api/auth/forgot` then sends real email over HTTPS.

## Option 2 — Classic SMTP (self-hosted / containers / any host allowing SMTP)

Set `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USER`, `SMTP_PASSWORD`,
`SMTP_FROM` (e.g. `AegisReview AI <no-reply@yourdomain>`), and
`PUBLIC_ORIGIN` (used to build the reset link). The app uses STARTTLS when
the server offers it. **Not recommended on Vercel** (see above).

## Option 3 — No email transport (default, honest)

Without any transport the app answers truthfully that self-service reset is
not configured, and an **Admin** can still reset any user's password from
**Admin console → Users & roles** (in-app, no email involved). This is the
current production state.

## Local development — real code path, captured "delivery"

A dev mail sink stores real .eml files so the entire flow can be exercised
locally:

```bash
python scripts/dev_mail_sink.py 1025
# app env:
SMTP_HOST=127.0.0.1 SMTP_PORT=1025 \
SMTP_FROM="AegisReview AI <dev@aegisreview.local>" \
PUBLIC_ORIGIN=http://localhost:8124
```

Use "Forgot password?" → the message lands in `dev_mailbox/*.eml` (branded
HTML + plain text). Verified end-to-end on 2026-12-27: request → captured
branded email → token → reset → old password 401 / new password 200.

## Anti-enumeration & security invariants (all tested)

- Known vs unknown addresses get the identical response; only a real
  mailbox receives mail.
- Tokens: single-use (replay → 400), hashed at rest, 30-minute expiry,
  newest request invalidates earlier links.
- A completed reset bumps the session epoch — every previously issued
  session dies.
- Weak passwords rejected (min length enforced server-side).
- No password or token is ever logged.
