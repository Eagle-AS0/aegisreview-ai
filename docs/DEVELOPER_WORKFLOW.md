# Developer Workflow (fix-verification loop)

The Developer role is the **only** role that can verify findings. This document describes the workflow as implemented (`aegis/reviews.py`, review routes in `aegis/api/app.py`, `REVIEW_TRANSITIONS` in `aegis/db.py`) with the observed server responses from the verification session (2026-12-24).

## 1. Assignment gate
* Developers see **only projects assigned to them** and **only reviews assigned to them**. Attempting to open an unassigned project returns **404** (observed: unassigned Developer → `GET /api/projects/{id}` 404).
* Access to a project includes the project chat with the owner.

## 2. Review queue
* `/app/reviews` (Developer → Review queue) lists assigned reviews. New assignments appear as **Assigned**.
* Statuses you drive (server-checked; invalid moves → 409, wrong role → 403):

| Workflow status (audit prompt) | Review status in code | Who sets it | Observed |
|---|---|---|---|
| New | `requested` | (created by requester) | — |
| Assigned | `assigned` | Admin assignment | 200 |
| Under Review | `under_review` | Developer (Start review / request-info flow) | 200 |
| Waiting for User | `additional_info_required` | Developer | pre-existing route |
| **Fix Suggested** | `fix_suggested` | **Developer** (+note to the user) | 200, requester blocked 403 |
| **Fix Submitted** | `fix_submitted` | **Requester only** (developer attempting → 403 observed) | 200 |
| **Verification in Progress** | `verification_in_progress` | **Developer** | 200 |
| **Resolved** | `resolved` | **Developer** (+ verification summary) | 200; terminal → 409 |
| **Reopened** | `reopened` | **Developer** (fix rejected, back to the loop) | 200 from open states; 409 after resolved |
| — | `completed` / `cancelled` | existing end states | unchanged |

* **Transition rules are server-side** (`REVIEW_TRANSITIONS`): e.g. `requested → resolved` is **409** even for the requester; a `resolved` review cannot be reopened (a new review request is the correct path — `409` observed).
* **Role rules are server-side:** only the assigned Developer may set developer statuses; only the requester may mark `fix_submitted`; Admins may assign but not verify.
* Verdicts (`verified` / `false_positive` / `needs_more_info`) remain per-finding, Developer-only, and are what flip a finding to `human_verified` (attributed with name + time). Completion still reverts unjudged findings to `automated`.

## 3. The loop in practice
1. **Start review** on an Assigned review → `under_review`.
2. Examine findings; you can request more info (**Waiting for User**) or **Fix Suggested** with a note telling the user exactly what to change (verified in the UI harness: button → prompt → status label updates).
3. The user reports **Fix Submitted** → press **Start verification** (`verification_in_progress`).
4. Verify the fix on the code. Then either **Resolve** (write the verification summary the user will see) or **Reopen** (say why the fix is not accepted).
5. A resolved review keeps its thread visible; history is never rewritten.

## 4. Chat with project owners
* Sidebar → **Project chat**: conversations for every project assigned to you. Owner messages arrive with unread badges (`/api/chat/unread`); reading stamps them read. You and the owner (plus platform admins) are the only participants.
* Chat is project-scoped; review threads stay the system of record for verdicts. **Messages never auto-resolve findings** — no chat action mutates finding or review state (by code: the chat routes only insert rows / stamp `read_at`).

## 5. AI configuration support
* Developers can be assigned AI-configuration tickets (`require_permission("tickets.ai_support")`); diagnostics are sanitized — no raw keys anywhere.

## What a Developer can never do (observed)
* Access unassigned projects/reviews (**404**), submit the user's “Fix Submitted” (**403**), read platform/Super-Admin surfaces (**403**), see other users' scans (**404**), or record verdicts on reviews not assigned to them (**403**).
