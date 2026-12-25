# ER Diagram — AegisReview AI

Complete entity-relationship diagram of the 28 application tables
(`aegis/db.py` ⇄ `supabase/migrations/` — verified to zero drift).

Notation: `||--o{` one-to-many (identifying, solid line) · `||--o|`
one-to-(zero or one) · `|o--o{` zero-or-one to zero-or-many (nullable FK).
Every relationship also names its `ON DELETE` action, which encodes the
ownership rule. All 47 model FKs are represented.

```mermaid
erDiagram
    %% ============================ identity ============================ %%
    users ||--o{ user_identities : "links (CASCADE)"
    users ||--o| developer_requests : "applies (CASCADE)"
    users ||--o{ password_reset_tokens : "requests (CASCADE)"
    users ||--o{ oauth_codes : "exchanges (CASCADE)"
    users ||--o{ projects : "owns (CASCADE)"
    users ||--o{ scans : "runs (CASCADE)"
    users ||--o{ support_tickets : "creates (CASCADE)"
    users ||--o{ system_notifications : "receives (CASCADE)"
    users ||--o{ api_keys : "holds (CASCADE)"
    users ||--o{ api_request_log : "makes (CASCADE)"
    users ||--o{ scan_jobs : "queues (CASCADE)"
    users ||--o{ ai_recommendations : "requests (CASCADE)"
    users ||--o| user_ai_provider_configs : "configures (CASCADE, 1:1 via UNIQUE FK)"
    users ||--o{ ai_connection_tests : "tests (CASCADE)"
    users ||--o{ reports : "generates (CASCADE)"
    users ||--o{ review_requests : "requests (CASCADE)"
    users ||--o{ project_files : "uploads (CASCADE)"

    users |o--o{ projects : "assigned to (SET NULL)"
    users |o--o{ findings : "verified_by (SET NULL)"
    users |o--o{ developer_requests : "reviewed_by (SET NULL)"
    users |o--o{ review_requests : "developer on (SET NULL)"
    users |o--o{ finding_verifications : "reviewer (SET NULL)"
    users |o--o{ review_messages : "author (SET NULL)"
    users |o--o{ project_messages : "sender (SET NULL)"
    users |o--o{ support_tickets : "assigned_to / developer (SET NULL)"
    users |o--o{ ticket_messages : "author (SET NULL)"
    users |o--o{ system_logs : "actor (SET NULL)"

    %% ============================ projects & scans ==================== %%
    projects ||--o{ scans : "contains (CASCADE)"
    projects ||--o{ project_files : "metadata (SET NULL)"
    projects ||--o{ project_health_scores : "history (CASCADE)"
    projects ||--o{ project_messages : "chat (CASCADE)"
    projects |o--o{ review_requests : "context (SET NULL)"
    projects |o--o{ scan_jobs : "queued for (SET NULL)"

    scans ||--o{ findings : "produces (CASCADE)"
    scans ||--o{ reports : "documented by (CASCADE)"
    scans ||--o{ project_files : "analysed files (CASCADE)"
    scans ||--o{ project_health_scores : "scores (CASCADE)"
    scans ||--o{ ai_recommendations : "AI suggestions (CASCADE)"
    scans ||--o{ review_requests : "human review of (CASCADE)"
    scans ||--o{ system_notifications : "notifies about (CASCADE)"
    scans |o--o{ scan_jobs : "resulted in (SET NULL)"

    %% ============================ human review ======================== %%
    review_requests ||--o{ finding_verifications : "verdicts (CASCADE)"
    review_requests ||--o{ review_messages : "thread (CASCADE)"
    findings ||--o{ finding_verifications : "verified in (CASCADE)"

    %% ============================ support ============================= %%
    support_tickets ||--o{ ticket_messages : "thread (CASCADE)"

    %% ============================ api product ========================= %%
    api_keys ||--o{ api_request_log : "authenticated calls (SET NULL)"

    %% ============================ rbac mirror ========================= %%
    role_permissions {
        varchar_32 id PK
        varchar_16 role
        varchar_64 permission
    }
    platform_settings {
        varchar_64 key PK
        text value
        timestamptz updated_at
    }
    supported_languages {
        varchar_32 id PK
        varchar_100 name UK
    }

    users {
        varchar_32 id PK
        varchar_255 email UK
        varchar_255 hashed_password "bcrypt only"
        userrole role "SUPER_ADMIN|ADMIN|DEVELOPER|SUPPORT|USER"
        boolean email_verified
        boolean onboarding_completed "drives first-time wizard"
        integer session_epoch "logout-everywhere"
        text avatar "size-capped data-URL"
        timestamptz created_at
    }
    user_identities {
        varchar_32 id PK
        varchar_32 user_id FK
        varchar_32 provider "google|github|microsoft|apple"
        varchar_255 provider_sub "UK with provider"
    }
    developer_requests {
        varchar_32 id PK
        varchar_32 user_id FK,UK "one application per user"
        varchar_20 status "pending|approved|rejected|info_required"
        varchar_32 reviewed_by_id FK
        timestamptz reviewed_at
    }
    password_reset_tokens {
        varchar_32 id PK
        varchar_32 user_id FK
        varchar_64 token_hash UK "sha256, never the JWT"
        timestamptz expires_at
        boolean used "single-use enforcement"
    }
    oauth_codes {
        varchar_32 id PK
        varchar_64 code UK
        varchar_32 user_id FK
        timestamptz expires_at
        boolean used
    }
    projects {
        varchar_32 id PK
        varchar_32 owner_id FK
        varchar_32 assigned_to_id FK "admin-managed dev assignment"
        varchar_255 slug "UK per owner"
        varchar_50 language
    }
    scans {
        varchar_32 id PK
        varchar_32 project_id FK
        varchar_32 owner_id FK
        varchar_512 target
        varchar_32 source_kind "snippet|upload|repo"
        scanstatus status
        integer score "0..100 denormalized"
        varchar_4 grade
        integer n_critical "denormalized counters"
        integer n_high
        integer n_medium
        integer n_low
        integer n_info
    }
    findings {
        varchar_32 id PK
        varchar_32 scan_id FK
        varchar_32 rule_id "engine rule"
        varchar_16 severity "CHECK: engine severities"
        varchar_16 status "open|fixed|ignored|false-positive"
        varchar_24 verification_state "automated|ai_suggested|pending_human_review|human_verified|human_false_positive|retest_required"
        varchar_32 fingerprint "triage identity across rescans"
        varchar_32 verified_by_id FK
        text evidence_json "typed accessors on model"
    }
    project_files {
        varchar_32 id PK
        varchar_32 scan_id FK
        varchar_32 project_id FK
        varchar_32 user_id FK
        varchar_255 file_name
        bigint file_size "metadata only - payload discarded"
        varchar_16 upload_type "file|zip"
    }
    reports {
        varchar_32 id PK
        varchar_32 scan_id FK
        varchar_32 user_id FK
        varchar_16 format "html|md|json|sarif|pdf"
    }
    project_health_scores {
        varchar_32 id PK
        varchar_32 project_id FK
        varchar_32 scan_id FK
        integer score
    }
    scan_jobs {
        varchar_32 id PK
        varchar_32 owner_id FK
        varchar_32 project_id FK
        varchar_32 scan_id FK
        varchar_16 status "queued|running|complete|failed|dead"
        integer attempts
        timestamp heartbeat_at
    }
    review_requests {
        varchar_32 id PK
        varchar_32 scan_id FK
        varchar_32 requester_id FK
        varchar_32 assigned_developer_id FK
        varchar_32 status "11-state lifecycle, server-enforced"
        text question
        text developer_summary
    }
    finding_verifications {
        varchar_32 id PK
        varchar_32 review_request_id FK
        varchar_32 finding_id FK "UK per review+finding"
        varchar_32 reviewer_id FK
        varchar_24 verdict "CHECK domain"
        text recommendation
    }
    review_messages {
        varchar_32 id PK
        varchar_32 review_request_id FK
        varchar_32 author_id FK
        boolean is_internal "staff-only"
    }
    project_messages {
        varchar_32 id PK
        varchar_32 project_id FK
        varchar_32 sender_id FK
        text body
        timestamptz read_at "receipt on participant fetch"
    }
    support_tickets {
        varchar_32 id PK
        varchar_32 creator_id FK
        varchar_32 assigned_to_id FK
        varchar_32 developer_id FK
        ticketstatus status
        varchar_32 category "CHECK: 7 categories"
        varchar_32 error_category "sanitized, never key material"
    }
    ticket_messages {
        varchar_32 id PK
        varchar_32 ticket_id FK
        varchar_32 author_id FK
        boolean is_internal
    }
    system_notifications {
        varchar_32 id PK
        varchar_32 user_id FK
        varchar_32 scan_id FK
        boolean is_read
    }
    system_logs {
        varchar_32 id PK
        varchar_32 actor_id FK
        varchar_80 action
        text details
        varchar_45 ip_address
    }
    api_keys {
        varchar_32 id PK
        varchar_32 user_id FK
        varchar_16 key_prefix
        varchar_64 key_hash UK "sha256"
        boolean revoked
    }
    api_request_log {
        varchar_32 id PK
        varchar_32 user_id FK
        varchar_32 api_key_id FK
        integer status_code
    }
    user_ai_provider_configs {
        varchar_32 id PK
        varchar_32 user_id FK,UK "one per user"
        varchar_32 provider
        text encrypted_api_key "Fernet token, never plaintext"
        varchar_8 key_tail
        varchar_64 key_fingerprint
    }
    ai_connection_tests {
        varchar_32 id PK
        varchar_32 user_id FK
        varchar_32 status "connected|invalid_api_key|..."
        varchar_32 error_category "sanitized"
        integer latency_ms
    }
    ai_recommendations {
        varchar_32 id PK
        varchar_32 scan_id FK
        varchar_32 user_id FK
        varchar_16 source "ai|rule - provenance kept separate"
        boolean verified
        text fix_example
    }
```

## Relationship kinds, summarized

| Kind | Pairs | How it reads |
|---|---|---|
| **One-to-one** | `users ↔ user_ai_provider_configs` (UNIQUE FK) · `users ↔ developer_requests` (UNIQUE FK) | a user has at most one BYOK config / one developer application |
| **One-to-many, owned (CASCADE)** | `users → projects/scans/findings/reports/…` · `projects → scans → findings` · `scans → findings/reports/ai_recommendations/…` · `review_requests → verifications/messages` · `support_tickets → ticket_messages` | deleting the parent deletes the owned tree (verified live, probe 6) |
| **One-to-many, referenced (SET NULL)** | `users → projects.assigned_to_id`, `findings.verified_by_id`, `review_requests.assigned_developer_id`, message authors, `system_logs.actor_id`, `scan_jobs.scan_id/project_id` | attribution is anonymized, history survives (probe 7) |
| **Many-to-many (via join table)** | `findings ↔ review_requests` through `finding_verifications` (with per-pair uniqueness) | a review covers many findings; a finding may be re-reviewed across reviews |
| **Ownership relationships** | everything the owner created is `ON DELETE CASCADE` from `users`/`projects`/`scans` | GDPR-style full deletion in one `DELETE` |
| **Developer assignment relationships** | `projects.assigned_to_id` (admin-granted workspace) · `review_requests.assigned_developer_id` (admin-granted review) · `support_tickets.developer_id` (admin-routed escalation) | the ONLY paths that give a developer access to someone else's data — all admin-controlled, all `SET NULL` |
| **Conversation / message relationships** | `projects → project_messages` · `review_requests → review_messages` · `support_tickets → ticket_messages` | three typed threads with distinct authorization scopes; no generic conversations table |
| **Scan ↔ finding** | `scans 1—N findings` with `fingerprint` carrying triage state across rescans | rescans create new scan rows; triage follows fingerprints |

Legacy note: `public.admins` (hand-built, not modeled by the app) exists in
the database, is RLS-walled, and is excluded from the diagram above.
