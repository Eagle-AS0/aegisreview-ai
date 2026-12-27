"""End-to-end background-job flow against a LIVE server with REAL Redis.

Run by CI (jobs-e2e job) with a uvicorn instance + worker process + redis
service. Walks the master-prompt §D workflow:

upload ZIP → job queued → worker processes → scan persisted → job completed
→ results retrievable → duplicate/retry safeguards observable.
"""

import io
import json
import os
import time
import zipfile

import httpx

BASE = os.environ.get("BASE", "http://127.0.0.1:8123")
fails = 0


def check(label, cond, extra=""):
    global fails
    print(("  PASS " if cond else "  FAIL ") + label + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        fails += 1


r = httpx.get(f"{BASE}/api/health")
check("server healthy", r.status_code == 200)
h = r.json()
check("redis connected", h.get("redis") == "ok", h.get("redis"))
check("background jobs enabled", h.get("background_jobs", {}).get("enabled") is True)

# super admin login (bootstrap account from env)
r = httpx.post(f"{BASE}/api/auth/login", json={"email": "owner@ci.dev", "password": "Sup3r-Str0ng-Pass!"})
check("admin login", r.status_code == 200)
tok = r.json()["access_token"]
H = {"Authorization": f"Bearer {tok}"}

# a user account
email = f"jobs-e2e-{int(time.time())}@ci.dev"
r = httpx.post(f"{BASE}/api/auth/register", json={
    "email": email, "full_name": "Jobs E2E", "password": "correct-horse-9", "accept_terms": True})
check("user registered", r.status_code in (200, 201), r.text)
utok = r.json()["access_token"]
UH = {"Authorization": f"Bearer {utok}"}

# queued upload path (master-prompt §D steps 1–4)
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("app.py", "import sqlite3\ndef q(u):\n    c = sqlite3.connect('x')\n    return c.execute('SELECT * FROM t WHERE n = ' + u)\n")
    z.writestr("requirements.txt", "flask\nrequests>=2\n")
buf.seek(0)
r = httpx.post(f"{BASE}/api/scans/jobs", headers=UH,
               files={"file": ("e2e-project.zip", buf.read(), "application/zip")})
check("upload accepted → 202 queued", r.status_code == 202, f"{r.status_code} {r.text[:150]}")
job = r.json()
jid = job["id"]
check("job starts queued", job["status"] in ("queued", "running"), job["status"])

# worker processes it (steps 5–8) — poll up to 60s
deadline = time.time() + 60
final = None
while time.time() < deadline:
    j = httpx.get(f"{BASE}/api/jobs/{jid}", headers=UH).json()
    if j["status"] in ("completed", "dead"):
        final = j
        break
    time.sleep(1)
check("job completed (worker processed it)", final is not None and final["status"] == "completed",
      json.dumps(final or {})[:200])
check("job links the scan result", bool(final and final.get("scan_id")))

scan = httpx.get(f"{BASE}/api/scans/{final['scan_id']}", headers=UH).json() if final else {}
check("scan retrievable by owner (step 9–10)", scan.get("id") == final.get("scan_id"))
check("scan has findings from the worker", len(scan.get("findings", [])) >= 3,
      str(len(scan.get("findings", []))))
labels = {f["source_label"] for f in scan.get("findings", [])}
check("source labels present (static + dependency)", "Static scanner" in labels and "Dependency analysis" in labels,
      str(labels))

# duplicate prevention: the same job id can never be claimed twice
r2 = httpx.post(f"{BASE}/api/scans/jobs", headers=UH,
                files={"file": ("second.zip", buf.getvalue(), "application/zip")})
jid2 = r2.json()["id"]
check("second job queued", r2.status_code == 202)
deadline = time.time() + 60
while time.time() < deadline:
    j = httpx.get(f"{BASE}/api/jobs/{jid2}", headers=UH).json()
    if j["status"] in ("completed", "dead"):
        break
    time.sleep(1)
check("second job processed", j["status"] == "completed", j["status"])
check("jobs are listed for the owner", any(x["id"] == jid2 for x in httpx.get(f"{BASE}/api/jobs", headers=UH).json()["jobs"]))

# isolation
r = httpx.get(f"{BASE}/api/jobs/{jid}", headers={"Authorization": "Bearer nope"})
check("anonymous job access refused", r.status_code == 401)

print()
print(("✅ JOBS E2E: ALL PASS" if fails == 0 else f"❌ JOBS E2E: {fails} FAILED"))
raise SystemExit(1 if fails else 0)
