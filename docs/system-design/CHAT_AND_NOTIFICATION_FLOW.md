# Chat & Notification Flow — AegisReview AI

## 1. User ↔ developer interaction

```mermaid
sequenceDiagram
    participant U as Project owner (browser)
    participant A as API (project_messages)
    participant D as Assigned developer (browser)
    participant DB as PostgreSQL

    U->>A: POST /api/projects/{id}/messages {body}
    A->>A: participant check (owner | assigned dev | platform admin)
    A->>DB: INSERT project_messages (read_at = NULL)
    D->>A: GET /api/chat/unread
    A-->>D: per-project unread counts (badge on nav + list)
    D->>A: GET /api/projects/{id}/messages
    A->>DB: thread + stamp read_at on rows the reader did NOT write
    A-->>D: messages (sender name, role chip, read state, time)
    D->>A: POST reply
    U->>A: poll/refresh → sees reply, unread badge clears after reading
```

**Design points**

* Project-scoped (chat belongs to the code it is about); review threads remain
  the system of record for verdicts.
* Participants are exactly: project owner, assigned Developer, platform
  admins. Support and strangers get **404** (existence hidden).
* Persistence: rows live in `project_messages` — conversations survive
  restarts; Redis is not involved.
* **Messages never auto-resolve findings** — chat routes only insert rows and
  stamp `read_at`; verification state changes only through review routes.
* Unread = `read_at IS NULL AND sender ≠ viewer`; counting and badges come
  from `GET /api/chat/unread` (server truth), rendered by the SPA on the nav
  item and conversation list.

## 2. Notification flow

```mermaid
flowchart LR
    subgraph Events
        S1["scan complete"] --> N
        T1["ticket responded / status changed"] --> N
        R1["review assigned / responded / completed"] --> N
    end
    N["notify(user_id, title, message, scan_id)<br/>INSERT system_notifications"]
    N --> B["bell counter (unread) + notifications view"]
    N --> L["deep-link to the scan when scan_id present"]
```

* `system_notifications` is DB-backed; the bell polls unread counts; "mark all
  read" is a single endpoint.
* Deliberate choice: chat messages do **not** generate notifications (the chat
  badge covers unread chat) — notification noise stays low and every
  notification still deep-links to real state.
* Everything visible to users is derived from DB state; nothing is faked or
  client-computed.
