# Chat System (project-scoped, user ↔ assigned developer)

Implemented in v2.4.0: `ProjectMessage` model (`aegis/db.py`), routes in `aegis/api/app.py`, UI in `aegis/static/js/app.js` (`renderChat`), styles in `aegis/static/css/app.css`.

## Data model
```
project_messages
  id            PK
  project_id    FK → projects.id (CASCADE)
  sender_id     FK → users.id (SET NULL)
  sender_role   str ("user" | "developer" | "admin" | "super_admin" | "support")
  body          str (≤4000 chars)
  read_at       nullable timestamp
  created_at    timestamp
```
Messages **persist** in the database — a conversation survives sessions, reloads and server restarts. There is no in-memory store.

## Routes
| Route | Who | Behaviour |
|---|---|---|
| `GET /api/projects/{id}/messages` | owner · assigned Developer · platform admins | thread (≤500 newest-first-ordered ascending); **stamps `read_at` on messages the viewer did not write** |
| `POST /api/projects/{id}/messages` | same participants | appends a message; empty/whitespace body → **422**; body truncated at 4000 chars |
| `GET /api/chat/unread` | any signed-in role (scoped) | unread counts per project for the caller's participation + total; drives the sidebar badges |
| `GET /api/projects/{id}` | owner · assigned Developer · admins | project detail incl. `unread_messages` |

Non-participants (including Support and strangers) get **404** — existence of a project is not leaked (verified: support → 404).

## Who can chat (verified)
* **Project owner** ↔ **Developer assigned to that project**.
* **Platform admins** can read/reply in any project thread (operational duty).
* Nobody else — observed 404 for Support and for unassigned Developers.

## Unread mechanics (verified)
* `read_at` is stamped **only** when a non-author fetches the thread.
* Your own sent messages never count as unread for you.
* `GET /api/chat/unread` returns per-project counts; the SPA renders a badge on the conversation row **and** on the sidebar “Project chat” nav item (cleared automatically after reading; best-effort, never blocks the page).

## UI (verified in jsdom against the live server)
* Sidebar group **Workspace → Project chat** for User and Developer roles.
* Left: conversation list with project name + unread badge. Right: thread with sender name, role chip (Developer / Project owner / Staff), body, read state (“unread” chip until the counterpart reads), relative time.
* Composer at the bottom; send → `POST` → optimistic refresh from the server (the harness confirms the sent message is persisted server-side and re-rendered).
* Failure states: conversation load errors render an explicit “Could not load conversation — <reason>” panel (never a silent empty box).

## Guarantees
1. **Messages never auto-resolve findings** — no chat route touches findings, reviews or verdicts; the only mutations are inserts and `read_at` stamps.
2. Chat is **project-scoped**, not global — context stays with the code it belongs to; review threads remain the system of record for verdicts.
3. The browser never decides permissions; every chat call re-checks participation server-side.
