# AI Provider & Model Workflow (BYOK)

**Bring your own key, fail closed, never trusted without human verification.**
This document describes the AI-provider workflow that exists in the code today (`aegis/providers.py`, `aegis/byok.py`, `aegis/ai.py`, `/settings/ai-provider`).

## 1. Who supplies the key

Every account configures **its own** provider credentials:

* **Provider:** any OpenAI-compatible endpoint registered in `providers.py` (OpenAI, Azure OpenAI, Groq, DeepSeek, OpenRouter, Together, Mistral, xAI, and self-hosted endpoints via a validated base URL).
* **Model:** free-text model identifier stored with the credential set (e.g. `gpt-4o-mini`) — it is displayed with every AI artefact.
* **API key:** encrypted at rest with Fernet (`aegis/crypto.py`); decrypted only in-memory for a single call; never logged, never returned by any endpoint, never rendered in the UI (the config page shows a masked identifier), never embedded in exports/PDF.

## 2. Configuration & connection test workflow

1. Open **Settings → AI Provider** (`/settings/ai-provider`, every role configures their own).
2. Choose provider, enter model + key, optionally a base URL. `validate_base_url()` rejects non-HTTPS and private/loopback/metadata addresses (SSRF-safe).
3. Press **Test connection** → `POST /api/ai-provider/test` performs a real, minimal call to the provider with the user's key.
   * **Success:** the response reports the real capability probe result; the UI shows `Connected` **only** after a real 2xx from the provider.
   * **Failure:** the response is **200 with `status:"failed"`** plus a sanitized `error_category` and the provider HTTP status — a failed test is a successful test-request, and the UI renders the failure truthfully. No key material is ever echoed.
4. The config page always shows: provider, model, masked key identifier, connection status, last test time, **last error** (sanitized), and provider capabilities — the transparency fields required by the audit prompt.

## 3. AI review workflow (opt-in, consent-based)

1. Open a finished scan → **AI recommendations** panel shows the configured provider/model or an explicit "not configured" state (no fake data).
2. The user must tick the consent checkbox — scan-derived findings and code snippets will be sent to *their own* provider.
3. `POST /api/scans/{id}/ai-review`:
   * no consent → **400**;
   * no usable configuration → **503** with the actionable message (fail-closed; rule-based scanning is unaffected);
   * provider error → **502** with a sanitized message; the failure is also recorded against the user's provider status so the config page shows the last error.
4. Returned suggestions are persisted as `AIRecommendation(source="ai", verified=False)` carrying `provider` and `model` — they are **never** merged into findings and **never** marked verified.
5. The only path to "human verified" is a Developer verdict inside an assigned review (Layer C). AI output without human verification is always rendered as **"AI suggestion · unverified"**.

## 4. What the audit verified (executed checks)

* `/api/ai-provider/test` returns 200 + failed-flag for an unreachable endpoint (probe).
* `/api/scans/{id}/ai-review` returns **503** with the actionable message when no provider is configured (probe).
* AI panel in the scan view renders the "AI suggestion / unverified" labels (jsdom harness).
* No endpoint returns a raw key; admin diagnostics are sanitized (probe + code invariant tests in pytest).

## 5. Boundaries

* AI is **never** required for scanning: the deterministic engine (53 rules, 22 languages) runs with no AI configuration at all.
* AI output never auto-resolves findings, never changes scores, and never marks anything verified.
* Staff see diagnostics (provider, model, status, error category) — never raw keys.
