# System Design Documentation

| Document | Contents |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | high-level architecture (diagram), component responsibilities, layer separation |
| [DATABASE_DESIGN.md](DATABASE_DESIGN.md) | ER diagram, every table, indexes, access-policy decisions |
| [API_DESIGN.md](API_DESIGN.md) | request-flow diagram, conventions, job & observability contracts |
| [AUTHENTICATION_AND_RBAC.md](AUTHENTICATION_AND_RBAC.md) | OAuth sequence diagram, sessions, roles, permission matrix, enforcement points |
| [SCANNING_PIPELINE.md](SCANNING_PIPELINE.md) | upload→scan pipeline + background jobs (diagrams), engine internals, error/recovery flow |
| [AI_INTEGRATION.md](AI_INTEGRATION.md) | BYOK provider sequence diagram, consent, fail-closed rules, monitoring |
| [CHAT_AND_NOTIFICATION_FLOW.md](CHAT_AND_NOTIFICATION_FLOW.md) | user↔developer interaction diagram, unread mechanics, notification flow |
| [DEPLOYMENT_ARCHITECTURE.md](DEPLOYMENT_ARCHITECTURE.md) | deployment diagram (Vercel/Supabase/Redis/workers), job topology, CI/CD flow |

All diagrams are Mermaid and match the implementation as of v2.5.0 (§16 round);
each claim is backed by the test suites listed in docs/INFRASTRUCTURE.md.
