# User Workflow (project owner)

End-to-end journey of a **User** (project owner) in the current build, with the server responses that were observed while verifying each step (2026-12-24, live probe + jsdom harness against the real app).

## 1. Get in
1. **Register** at `/register` (role: User) → sign in at `/login`. Wrong credentials → `401 Incorrect email or password`; 10 failures in 60s → `429`.
2. You land on `/app/dashboard`: your scans, projects, findings overview, unread chat badge in the sidebar.

## 2. Analyze code
1. **Paste a snippet** (Run analysis) or **upload a ZIP** — invalid archives are rejected with a specific error (traversal/bomb/size guards, observed 400/422).
2. The deterministic engine returns findings, score and grade — no AI required.
3. **Read findings:** every finding shows `source_label` — *Static scanner* or *Dependency analysis* — so you always know where a finding came from. Expand for why-it-matters, how-to-fix, and (later) any human-verification badge.

## 3. Ask a real developer (fix-verification loop)
1. On a scan, **Request human review** (`POST /api/scans/{id}/review-request`) → status **Review Requested**.
2. An admin assigns a Developer (**Assigned**). You can watch the status; you cannot set developer statuses (**403** observed when attempted).
3. The Developer may answer **Fix Suggested** with a note. The review thread shows it and you now get the **“I submitted the fix”** button.
4. Apply the fix, press the button (**Fix Submitted**) — observed: developer gets **Start verification**; you cannot verify yourself (**403** if attempted).
5. The Developer marks **Verification in Progress**, then **Resolved** (their summary is recorded) — or **Reopened** if the fix is not accepted (then fix step 4 again). Invalid moves are rejected server-side (**409** observed for requested→resolved and resolved→reopened).
6. Only a Developer's verdict makes a finding **human verified** — attributed, with time and name. AI suggestions stay “unverified” labels.

## 4. Talk to your developer (project chat)
1. Sidebar → **Project chat** (visible for your role; unread count on the nav item).
2. Pick the project conversation, read the thread, send messages. Participants are you, your assigned Developer, and platform admins — nobody else (**404** observed for support/non-participants).
3. Reading the conversation marks incoming messages read; the unread badge clears (verified in the harness).

## 5. Get help (support tickets — full creator lifecycle)
1. **New ticket** → created `open`.
2. You can **reply** to your own ticket at any time before it is closed (`POST /api/tickets/{id}/messages` — verified 201; if support had responded, the ticket returns to the queue as `open`).
3. When your issue is solved **you** close it: **Close ticket (resolved)** → `closed` (**200** observed; further replies/closes → **409**).
4. Support responses and the whole history stay visible on the ticket.

## 6. Reports & export
Export any scan as HTML / Markdown / JSON / SARIF / PDF (`GET /api/scans/{id}/export?fmt=`). Exports reflect the same source labels and verification badges as the UI.

## What the user can never do (enforced server-side, observed)
* Set developer-only review statuses (`403`), record verdicts (`403`), read other users' scans/projects/tickets (`404`), read platform admin or Super-Admin surfaces (`403`), or use the v1 API without a key (`401`).
