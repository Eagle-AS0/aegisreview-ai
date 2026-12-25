# AI Integration — AegisReview AI (BYOK, fail-closed)

## 1. Provider integration flow

```mermaid
sequenceDiagram
    participant U as User (browser)
    participant A as API (ai.py / byok.py)
    participant K as Fernet vault (ai_provider_configs)
    participant P as User's AI provider (OpenAI-compatible)

    U->>A: save provider + model + API key (+ base URL)
    A->>A: validate_base_url (HTTPS only, no private/loopback/metadata — SSRF-safe)
    A->>K: store key encrypted at rest; return masked identifier only
    U->>A: POST /api/ai-provider/test
    A->>P: minimal real call with the user's key
    alt 2xx
        A-->>U: status connected (UI shows "Connected" only after a real 2xx)
    else failure
        A-->>U: 200 + status:"failed" + sanitized error_category (a failed test ran)
    end
    U->>A: POST /api/scans/{id}/ai-review (consent: true)
    A->>K: decrypt key for ONE call (never persisted/logged/serialized)
    A->>P: findings + snippets (only after explicit consent)
    alt no usable config
        A-->>U: 503 + actionable message (fail-closed; rule scanning unaffected)
    else provider error
        A-->>U: 502 sanitized; failure recorded on the config status
    else success
        A-->>U: suggestions persisted as AIRecommendation(source="ai", verified=False)
        Note over U: rendered "AI suggestion · unverified", with provider + model
    end
```

## 2. Architecture rules (tested)

1. **Only user-owned keys.** No platform key exists anywhere. Staff surfaces show sanitized diagnostics (provider, model, error *category*) — never key material; `ProviderCredentials.__repr__` redacts by construction.
2. **Fail closed.** No configuration → 503 with the exact remedy in the message. The deterministic engine keeps working without any AI involvement.
3. **AI output is never a finding and never verified.** Suggestions live in `ai_recommendations` (`verified=False`); the only path to `human_verified` is a Developer verdict in an assigned review (Layer C).
4. **Consent first.** Findings/snippets leave the platform only after the user ticks consent for that scan; the engine never sends code silently.
5. **Transparency fields** on the config page: provider, model, masked key identifier, connection status, last test time, last error (sanitized), capabilities.

## 3. Failure monitoring

* `record_test(...)` stores the outcome of every connection test and review-time
  failure on the user's config (`status`, `error_category`, `http_status`) —
  surfaced in the config page and staff diagnostics.
* Metrics: AI outcomes are visible via `/api/metrics` job/provider counters;
  audit log records provider/model per AI review (never keys).

Supported providers are the OpenAI-compatible registry entries in
`aegis/providers.py` (OpenAI, Azure OpenAI, Groq, DeepSeek, OpenRouter,
Together, Mistral, xAI, self-hosted via validated base URL) — BYOK only.
