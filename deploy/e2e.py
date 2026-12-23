"""End-to-end production verification for AegisReview AI.

Runs the full feature matrix against any BASE_URL — the local server backed
by Supabase Postgres, or the live Vercel deployment:

    BASE_URL=https://<deployment> python deploy/e2e.py

Covers: static pages, auth (register/login/refresh/me/profile), snippet +
ZIP + repository scanning, severity/findings/triage, all four export
formats, report history, CI policy gate, projects, tickets (user → admin
respond → status), notifications, languages, stats, rules, honest AI
state, admin console endpoints + role management, and cleanup of the
artifacts it created. Exits non-zero on any failure.
"""
from __future__ import annotations

import io
import os
import sys
import time
import zipfile

import httpx

BASE = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("BASE_URL", "http://localhost:8126")).rstrip("/")
STAMP = str(int(time.time()))
EMAIL = f"e2e_{STAMP}@example.com"  # example.com: validator-safe stand-in domain
PASSWORD = "E2eTest123!pass"
DEMO_EMAIL = "demo@aegis.dev"
DEMO_PASSWORD = "aegis-demo-2024"

SAMPLE = """import hashlib, pickle, sqlite3, os
from flask import Flask, request, send_file
app = Flask(__name__)
app.secret_key = "s3cr3t"
conn = sqlite3.connect("shop.db")

@app.route("/login", methods=["POST"])
def login():
    email = request.form["email"]
    cur = conn.cursor()
    cur.execute(f"SELECT * FROM users WHERE email = '{email}'")
    row = cur.fetchone()
    return {"ok": bool(row)}

@app.route("/export")
def export():
    return send_file(os.path.join("/var/www/uploads", request.args["name"]))

@app.route("/restore", methods=["POST"])
def restore():
    return {"n": len(pickle.loads(request.data))}
"""

ZIP_FILES = {
    "app.py": "import os\nos.system('convert ' + name + ' out.png')\n",
    "util.py": "import hashlib\ndef h(p):\n    return hashlib.md5(p.encode()).hexdigest()\n",
    "conf.py": "API_KEY = 'changeme-in-source'\n",
}

passed, failed = [], []


def check(name: str, cond: bool, detail: str = ""):
    (passed if cond else failed).append(name)
    print(("PASS  " if cond else "FAIL  ") + name + (f"  [{detail}]" if detail and not cond else ""))


def main() -> int:
    c = httpx.Client(base_url=BASE, timeout=90.0)
    print(f"== E2E against {BASE} ==\n")

    # ---- pages & meta ----------------------------------------------------
    r = c.get("/")
    check("landing page served", r.status_code == 200 and "AegisReview" in r.text
          and "landing.js" in r.text, f"{r.status_code}")
    r = c.get("/app")
    check("app shell served", r.status_code == 200 and "app.js" in r.text, f"{r.status_code}")
    r = c.get("/static/css/tokens.css")
    check("static assets served", r.status_code == 200 and ":root" in r.text, f"{r.status_code}")
    r = c.get("/api/health")
    check("health endpoint", r.status_code == 200 and r.json().get("status") in ("ok", "healthy"),
          f"{r.status_code} {r.text[:80]}")

    # ---- auth ------------------------------------------------------------
    r = c.post("/api/auth/register", json={"email": EMAIL, "full_name": "E2E Tester",
                                           "password": PASSWORD})
    check("register", r.status_code == 201, f"{r.status_code} {r.text[:120]}")
    if r.status_code != 201:
        print(f"\n== aborting: register failed ({r.status_code}) ==")
        return 1
    tok = r.json()
    H = {"Authorization": f"Bearer {tok.get('access_token', '')}"}
    r = c.get("/api/auth/me", headers=H)
    check("me after register", r.status_code == 200 and r.json()["email"] == EMAIL
          and r.json()["role"] == "user", f"{r.status_code} {r.text[:120]}")

    r = c.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    check("login", r.status_code == 200, f"{r.status_code}")
    r = c.post("/api/auth/refresh", json={"refresh_token": tok.get("refresh_token", "")})
    check("token refresh", r.status_code == 200, f"{r.status_code} {r.text[:100]}")
    r = c.patch("/api/auth/profile", headers=H,
                json={"phone": "+91 99999 00001", "bio": "e2e profile"})
    check("profile update", r.status_code == 200 and r.json()["phone"] == "+91 99999 00001",
          f"{r.status_code}")

    # ---- demo (seeded admin) --------------------------------------------
    rd = c.post("/api/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
    check("demo admin login (seeded)", rd.status_code == 200, f"{rd.status_code} {rd.text[:100]}")
    if rd.status_code != 200:
        print(f"\n== aborting: demo login failed ({rd.status_code}) ==")
        return 1
    DH = {"Authorization": f"Bearer {rd.json()['access_token']}"}
    r = c.get("/api/auth/me", headers=DH)
    check("demo role is admin", r.status_code == 200 and r.json()["role"] == "admin",
          f"{r.status_code} {r.text[:80]}")

    # ---- snippet scan ----------------------------------------------------
    r = c.post("/api/scans/snippet", headers=H,
               json={"code": SAMPLE, "filename": "app/views.py", "language": "python"})
    check("snippet scan", r.status_code == 200 and r.json()["findings"], f"{r.status_code}")
    scan = r.json()
    sid = scan.get("id", "")
    check("scan has critical findings & verdict", scan.get("n_critical", 0) >= 1
          and scan.get("verdict") == "Block release",
          f"crit={scan.get('n_critical')} verdict={scan.get('verdict')}")
    f0 = scan["findings"][0]
    check("finding carries trace/severity", bool(f0.get("severity")) and bool(f0.get("title")),
          str(f0)[:80])

    # triage
    r = c.patch(f"/api/findings/{f0['id']}", headers=H,
                json={"status": "fixed", "note": "e2e fixed"})
    check("finding triage", r.status_code == 200 and r.json()["status"] == "fixed",
          f"{r.status_code} {r.text[:100]}")

    # ---- exports (4 formats) --------------------------------------------
    for fmt, needle in (("html", "<!DOCTYPE"), ("markdown", "#"),
                        ("json", "findings"), ("sarif", "SARIF")):
        r = c.get(f"/api/scans/{sid}/export", headers=H, params={"fmt": fmt})
        ok = r.status_code == 200 and needle.lower() in r.text[:4000].lower()
        check(f"export {fmt}", ok, f"{r.status_code} {r.text[:80]}")

    # ---- report history ---------------------------------------------------
    r = c.post(f"/api/scans/{sid}/reports", headers=H, json={"format": "html"})
    check("generate report", r.status_code == 200, f"{r.status_code} {r.text[:100]}")
    r = c.get("/api/reports", headers=H)
    check("report history", r.status_code == 200 and len(r.json()) >= 1, f"{r.status_code}")
    if r.status_code == 200 and r.json():
        rid = r.json()[0]["id"]
        r = c.get(f"/api/reports/{rid}", headers=H)
        check("report download", r.status_code == 200 and "<!DOCTYPE" in r.text[:200],
              f"{r.status_code}")

    # ---- ZIP upload scan ---------------------------------------------------
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in ZIP_FILES.items():
            zf.writestr(name, content)
    buf.seek(0)
    r = c.post("/api/scans/upload", headers=H,
               files={"file": ("vulnproj.zip", buf.getvalue(), "application/zip")})
    check("ZIP upload scan", r.status_code == 200 and r.json().get("n_critical", 0) >= 1,
          f"{r.status_code} {r.text[:140]}")
    zip_scan = r.json()

    # ---- CI policy gate (vulnerable input must fail → 409) -----------------
    buf2 = io.BytesIO()
    with zipfile.ZipFile(buf2, "w") as zf:
        zf.writestr("bad.py", "import os\nos.system(name)\n")
    buf2.seek(0)
    r = c.post("/api/ci/gate", headers=H,
               files={"file": ("bad.zip", buf2.getvalue(), "application/zip")},
               data={"max_critical": "0"})
    check("CI gate blocks vulnerable code (409)", r.status_code == 409, f"{r.status_code}")

    # ---- projects -----------------------------------------------------------
    r = c.post("/api/projects", headers=H,
               json={"name": f"E2E Project {STAMP}", "description": "created by e2e"})
    check("create project", r.status_code == 201, f"{r.status_code} {r.text[:100]}")
    project = r.json() if r.status_code == 201 else {}
    pid = project.get("id", "")
    r = c.get("/api/projects", headers=H)
    check("list projects", r.status_code == 200 and any(p["id"] == pid for p in r.json()),
          f"{r.status_code}")
    r = c.get(f"/api/projects/{pid}/health", headers=H)
    check("project health history", r.status_code == 200, f"{r.status_code} {r.text[:80]}")

    # ---- repository scan (live network clone) --------------------------------
    r = c.post("/api/scans/repo", headers=H,
               json={"url": "https://github.com/octocat/Hello-World"}, timeout=120)
    check("repository scan (real clone)", r.status_code == 200,
          f"{r.status_code} {r.text[:140]}")

    # ---- AI: honest not-configured contract ------------------------------------
    r = c.get("/api/ai/status")
    st = r.json() if r.status_code == 200 else {}
    check("AI status endpoint (honest: enabled=false, consent_required)",
          r.status_code == 200 and st.get("enabled") is False
          and st.get("consent_required") is True,
          f"{r.status_code} {r.text[:100]}")
    r = c.post(f"/api/scans/{sid}/ai-review", headers=H, json={"consent": False})
    check("AI requires consent (400)", r.status_code == 400, f"{r.status_code}")
    r = c.post(f"/api/scans/{sid}/ai-review", headers=H, json={"consent": True})
    check("AI honest 400/503 when unconfigured", r.status_code in (400, 503),
          f"{r.status_code} {r.text[:100]}")

    # ---- tickets (user → admin respond → status) -------------------------------
    r = c.post("/api/tickets", headers=H,
               json={"subject": f"E2E ticket {STAMP}", "message": "please respond"})
    check("create ticket", r.status_code == 201, f"{r.status_code} {r.text[:100]}")
    ticket = r.json() if r.status_code == 201 else {}
    tid = ticket.get("id", "")
    r = c.get("/api/tickets", headers=H)
    check("list own tickets", r.status_code == 200 and any(t["id"] == tid for t in r.json()),
          f"{r.status_code}")
    r = c.post(f"/api/tickets/{tid}/respond", headers=DH, json={"response": "e2e response"})
    check("admin responds to ticket", r.status_code == 200
          and r.json().get("status") == "responded", f"{r.status_code} {r.text[:120]}")
    # status transitions are support-privilege (PDF DFD Support 3.0/5.0)
    r = c.patch(f"/api/tickets/{tid}/status", headers=H, json={"status": "closed"})
    check("ticket status blocked for plain user (403)", r.status_code == 403,
          f"{r.status_code} {r.text[:80]}")
    r = c.patch(f"/api/tickets/{tid}/status", headers=DH, json={"status": "closed"})
    check("support closes ticket", r.status_code == 200 and r.json()["status"] == "closed",
          f"{r.status_code} {r.text[:100]}")

    # ---- notifications -----------------------------------------------------------
    r = c.get("/api/notifications", headers=DH)
    check("admin notified of ticket", r.status_code == 200 and len(r.json()) >= 1,
          f"{r.status_code}")
    r = c.get("/api/notifications", headers=H)
    check("user has scan notification", r.status_code == 200 and len(r.json()) >= 1,
          f"{r.status_code}")

    # ---- languages / stats / rules ------------------------------------------------
    r = c.get("/api/languages", headers=H)
    check("22+ languages seeded", r.status_code == 200 and len(r.json()) >= 22,
          f"{r.status_code} n={len(r.json()) if r.status_code==200 else '?'}")
    r = c.get("/api/stats", headers=H)
    check("stats", r.status_code == 200 and r.json().get("total_scans", 0) >= 2,
          f"{r.status_code} {r.text[:100]}")
    r = c.get("/api/rules")
    check("rule catalog", r.status_code == 200 and len(r.json()) >= 53, f"{r.status_code}")

    # ---- admin console ------------------------------------------------------------
    r = c.get("/api/admin/overview", headers=DH)
    check("admin overview", r.status_code == 200, f"{r.status_code} {r.text[:80]}")
    r = c.get("/api/admin/users", headers=DH)
    check("admin users list", r.status_code == 200 and any(u["email"] == EMAIL for u in r.json()),
          f"{r.status_code}")
    r = c.get("/api/admin/logs", headers=DH)
    check("admin system activity", r.status_code == 200, f"{r.status_code}")
    r = c.get("/api/admin/scans", headers=DH)
    check("admin analysis records", r.status_code == 200, f"{r.status_code}")
    # RBAC: normal user must be rejected from admin routes
    r = c.get("/api/admin/users", headers=H)
    check("RBAC blocks non-admin from admin routes", r.status_code == 403,
          f"{r.status_code}")
    # role management: promote then demote the e2e user
    r = c.get("/api/admin/users", headers=DH)
    uid = next((u["id"] for u in r.json() if u["email"] == EMAIL), None)
    r = c.patch(f"/api/admin/users/{uid}", headers=DH, json={"role": "developer"})
    check("admin assigns developer role", r.status_code == 200 and r.json()["role"] == "developer",
          f"{r.status_code} {r.text[:100]}")
    r = c.patch(f"/api/admin/users/{uid}", headers=DH, json={"role": "user"})
    check("admin restores user role", r.status_code == 200 and r.json()["role"] == "user",
          f"{r.status_code}")

    # ---- role dashboards: shell, assignment, developer visibility, reports ------
    for page in ("admin", "developer", "support", "findings", "unknown-page"):
        r = c.get(f"/app/{page}")
        check(f"SPA shell served for /app/{page}", r.status_code == 200 and "app.js" in r.text,
              f"{r.status_code}")
    r = c.patch(f"/api/admin/users/{uid}", headers=DH, json={"role": "developer"})
    check("promote e2e user to developer for assignment flow",
          r.status_code == 200 and r.json()["role"] == "developer", f"{r.status_code}")
    ru = c.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    HU = {"Authorization": f"Bearer {ru.json().get('access_token', '')}"} if ru.status_code == 200 else H
    r = c.patch(f"/api/projects/{pid}", headers=DH, json={"assigned_to_id": uid})
    check("admin assigns project to developer",
          r.status_code == 200 and r.json().get("assigned_to_id") == uid,
          f"{r.status_code} {r.text[:100]}")
    r = c.get("/api/projects", headers=HU)
    check("assigned developer sees the project",
          r.status_code == 200 and any(p["id"] == pid for p in r.json()), f"{r.status_code}")
    r = c.get(f"/api/projects/{pid}/health", headers=HU)
    check("developer reads assigned project health", r.status_code == 200,
          f"{r.status_code} {r.text[:80]}")
    r = c.patch(f"/api/projects/{pid}", headers=HU, json={"assigned_to_id": None})
    check("RBAC blocks non-admin project assignment", r.status_code == 403, f"{r.status_code}")
    r = c.patch(f"/api/projects/{pid}", headers=DH, json={"assigned_to_id": None})
    check("admin unassigns project",
          r.status_code == 200 and r.json().get("assigned_to_id") is None, f"{r.status_code}")
    r = c.get("/api/admin/reports", headers=DH)
    check("admin reports history", r.status_code == 200 and isinstance(r.json(), list),
          f"{r.status_code}")
    r = c.get("/api/admin/reports", headers=H)
    check("RBAC blocks non-admin reports history", r.status_code == 403, f"{r.status_code}")
    # one demo account per role (shown on the login screen)
    for dem, drole in (("demo@aegis.dev", "admin"), ("user@aegis.dev", "user"),
                       ("developer@aegis.dev", "developer"), ("support@aegis.dev", "support")):
        r = c.post("/api/auth/login", json={"email": dem, "password": "aegis-demo-2024"})
        check(f"demo {drole} account login", r.status_code == 200
              and r.json().get("user", {}).get("role") == drole,
              f"{r.status_code} {r.text[:80]}")
    # admin password reset: new password works, old one is refused
    r = c.patch(f"/api/admin/users/{uid}", headers=DH, json={"password": "E2eReset123!"})
    check("admin resets user password", r.status_code == 200, f"{r.status_code} {r.text[:80]}")
    r = c.post("/api/auth/login", json={"email": EMAIL, "password": "E2eReset123!"})
    check("login works with reset password", r.status_code == 200, f"{r.status_code}")
    r = c.post("/api/auth/login", json={"email": EMAIL, "password": PASSWORD})
    check("old password refused after reset", r.status_code == 401, f"{r.status_code}")
    r = c.patch(f"/api/admin/users/{uid}", headers=DH, json={"role": "user"})
    check("restore e2e user role (final)", r.status_code == 200 and r.json()["role"] == "user",
          f"{r.status_code}")

    # ---- cleanup (artifacts this run created) ---------------------------------------
    r = c.delete(f"/api/scans/{sid}", headers=H)
    check("cleanup: delete snippet scan", r.status_code == 204, f"{r.status_code}")
    r = c.delete(f"/api/scans/{zip_scan.get('id', '')}", headers=H)
    check("cleanup: delete zip scan", r.status_code == 204, f"{r.status_code}")
    r = c.delete(f"/api/projects/{pid}", headers=H)
    check("cleanup: delete project", r.status_code == 204, f"{r.status_code}")

    print(f"\n== {len(passed)} passed, {len(failed)} failed ==")
    if failed:
        print("FAILED:", ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
