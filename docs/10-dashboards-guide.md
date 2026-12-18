# 10 — Using the four dashboards

Every signed-in user lands on their role's own dashboard with its own
sidebar. This page explains what each workspace does and how to work in it.

## Admin — `/app/admin`

**For:** the person who runs the platform.

| Tab | What you do there |
|---|---|
| Overview | Platform statistics: users, scans, findings, tickets, role distribution, recent activity |
| Users & roles | Promote/demote (role select), Disable/Enable accounts, **Reset password** |
| Projects | All projects across users, including developer assignment |
| Reports | Every generated report — **View** in browser or download |
| Activity | Full system log (sign-ins, role changes, scans, ticket events) |
| Tickets | All support tickets |
| Analysis | Scan records across the platform |
| Languages | Enable/disable the analysis target languages |

Guard rails: you cannot change your own role, deactivate yourself, or
assign projects to non-developers — the server refuses these, not just the
UI.

## User — `/app/overview`

**For:** anyone who wants to scan their own code.

1. **New scan** — paste a snippet, drop a ZIP, or give a repository URL.
2. **Findings** — triage each issue (open/fixed/ignored) with notes;
   severity, file/line and the data-flow trace are shown inline.
3. **Projects** — group scans by application; delete what you no longer need.
4. **Reports** — **View** a report in the browser (Print → Save as PDF),
   **Download** HTML/Markdown/JSON/SARIF, or jump back to the scan.
5. **Support tickets** — open a ticket; support replies appear in the thread.

## Developer — `/app/developer`

**For:** engineers handed specific projects.

- The dashboard lists **only projects an admin assigned to you** — you
  cannot see anyone else's work.
- Open a project/scan to review findings, severity and risk, follow the
  remediation guidance, and triage findings on those scans.
- Assigned tickets are visible under Tickets.
- Nothing here is simulated: assignment happens in Admin → Projects, and
  revoking it removes visibility immediately.

## Support — `/app/support`

**For:** the ticket desk.

1. **Ticket desk** — status tiles (open/responded/forwarded/closed), a
   filterable queue with search.
2. Open a ticket to read the thread, **reply** (the user sees it in their
   Notifications), **forward** to developers, or **close** it.
3. **All tickets** — the complete history; **Notifications** — your feed.
4. Status transitions are enforced server-side: only support/admin can
   change them.

## Shared pages (every role)

- **Rule catalog** — all53 rules with CWEs and severities.
- **API & CI** — copy-paste pipeline integration with the CI gate.
- **Help & guide** — onboarding: first scan, severity meanings, score/
  grade/verdict, report formats, where to get help.
- **My profile** (user card, bottom-left) — name, phone, bio.
- **Theme** (topbar) — dark/light, remembered per browser.
- **New scan** (topbar) — one-click jump to the scanner.
