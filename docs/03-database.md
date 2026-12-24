# 03 — Database

## What runs where

| Environment | Database | Connection |
|---|---|---|
| **Production (Vercel)** | **PostgreSQL** on Supabase (project `ikmopfgsmifnsycpbtfe`, region eu-west-1) | `POSTGRES_URL` env var, injected by the Vercel↔Supabase integration |
| **Local development** | **SQLite** file `aegis.db` (zero config) | automatic fallback when no URL is set |
| **Tests** | SQLite (temporary file / in-memory) | `tests/` fixtures |

The database type is **PostgreSQL 15+** in production (Supabase's managed
Postgres; the logical database name is the Supabase default, `postgres`).
Schema management does **not** use Alembic: on startup the app compares the
live schema to the SQLAlchemy models and applies additive migrations
(`ALTER TABLE … ADD COLUMN`) automatically — see `_ensure_schema` in
`aegis/db.py`.

## Tables and relationships

12 tables, defined in `aegis/db.py`:

```
users ──────────────┬──< scans ──< findings
   │                ├──< reports
   │                ├──< support_tickets ──< (ticket messages are embedded
   │                │        │                  in support_tickets table)
   │                ├──< system_notifications
   │                └──< system_logs
   │
projects ───────────┬──< scans                (scan.project_id → projects)
   │                ├──< project_files
   │                ├──< project_health_scores
   │                └──> users (owner_id)     └─ assigned_to_id (Developer)
   │
scans ──────────────┬──< findings
   │                ├──< reports
   │                └──< ai_recommendations
   │
supported_languages            (seeded reference data)
system_logs                    (admin activity trail)
```

| Table | Key columns | Notes |
|---|---|---|
| `users` | id, email (unique), password_hash, role, full_name, is_active | Roles: `admin`, `user`, `developer`, `support` |
| `projects` | id, name, owner_id → users, **assigned_to_id → users (nullable, SET NULL)** | Assignment targets the Developer workspace |
| `scans` | id, user_id → users, project_id → projects (nullable), status, score, verdict, n_* counts | One scan = one analyzed input (snippet / ZIP / repo) |
| `findings` | id, scan_id → scans, rule_id, severity, title, file, line, trace | Data-flow trace stored as JSON |
| `reports` | id, scan_id → scans, user_id → users, format (html/md/json/sarif) | Generated export artifacts |
| `support_tickets` | id, opened_by_id → users, assignee_id → users, status, subject, body, thread (JSON) | status ∈ open/responded/forwarded/closed |
| `project_messages` | id, project_id → projects(id) CASCADE, sender_id → users(id) SET NULL, sender_role, body ≤4000, read_at, created_at | project-scoped user ↔ assigned-developer chat (v2.4.0) |
| `system_notifications` | id, user_id → users, kind, payload, read_at | Per-user bell feed |
| `system_logs` | id, actor_id → users, action, detail (JSON), created_at | Admin "System activity" feed |
| `project_files` | id, project_id → files index from ZIP/repo uploads | |
| `project_health_scores` | id, project_id, score, computed_at | Health endpoint data |
| `ai_recommendations` | id, scan_id, finding_id, body, model | Only written when AI review ran |
| `supported_languages` | language id, display name, enabled flag | Admin-editable via `/api/admin/languages` |

Foreign keys use `ON DELETE SET NULL` for optional links (e.g. removing a user
clears `projects.assigned_to_id`) and cascade where deletion is explicit
(projects own their files/scores).

## Migrations

- **No migration files to run by hand.** Startup (`_ensure_schema`) adds any
  missing columns/tables the current code expects. This covers both SQLite
  (dev) and PostgreSQL (prod).
- For local schema inspection: `sqlite3 aegis.db .schema` (dev) or the
  Supabase SQL editor (prod).
- Seed data: `SEED_DEMO=true` creates `demo@aegis.dev` / `aegis-demo-2024`
  (admin) with one sample scan on first boot.
