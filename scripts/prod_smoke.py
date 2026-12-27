"""Production smoke test — executes the real user journey against the LIVE
deployment and prints PASS/FAIL evidence per step. Labeled QA account only;
creates a small, clearly-named data trail (never touches other users).

Steps: register (or login if the probe account exists) → duplicate-signup
rejection → project create → snippet scan with findings → ZIP upload with
findings → report generation → health fields. Results are written to
results/prod_smoke.json for the CI workflow to commit back.

Usage: BASE=https://aegisreview-ai.vercel.app python scripts/prod_smoke.py
"""

from __future__ import annotations

import io
import json
import os
import sys
import time
import zipfile

import httpx

BASE = os.environ.get("BASE", "https://aegisreview-ai.vercel.app")
QA_EMAIL = os.environ.get("QA_EMAIL", "qa-probe@aegis.dev")
QA_PASSWORD = os.environ.get("QA_PASSWORD", "Qa-Pr0be-Pass-2026!")
SA_EMAIL = os.environ.get("SUPER_ADMIN_EMAIL", "")
SA_PASSWORD = os.environ.get("SUPER_ADMIN_PASSWORD", "")
QA_NAME = "QA Probe (automated)"

VULN = '''
import sqlite3, os, hashlib, pickle
def find_user(name):
    conn = sqlite3.connect("app.db")
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE name = '%s'" % name)
    return cur.fetchall()
API_KEY = "ak_live_9f8e7d6c5b4a3f2e1d0c7b6a5f4e3d2c"
def run(cmd):
    os.system("ls " + cmd)
'''

results: list[dict] = []


SA = {"Authorization": ""}  # super-admin header, set when creds provided


def capture_diagnostics(c: httpx.Client) -> str:
    """When any 5xx occurs, pull the admin diagnostics ring (exception class
    + route + message) so the root cause lands in the evidence file."""
    if not SA.get("Authorization"):
        return ""
    try:
        r = c.get("/api/admin/diagnostics", headers=SA, timeout=30)
        if r.status_code == 200:
            errs = r.json().get("errors", [])[:10]
            return json.dumps(errs, indent=2)
        return f"diagnostics endpoint: {r.status_code}"
    except Exception as e:  # noqa: BLE001
        return f"diagnostics unavailable: {e!r}"


def step(name: str, ok: bool, detail: str, c: httpx.Client | None = None) -> None:
    if not ok and c is not None:
        detail += "\n-- diagnostics --\n" + capture_diagnostics(c)
    results.append({"step": name, "ok": bool(ok), "detail": detail})
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)


def evaluate_only() -> int:
    """CI second step: fail the job if the recorded run has failures
    (the run itself always commits its evidence first)."""
    try:
        data = json.load(open("results/prod_smoke.json"))
    except Exception as e:  # noqa: BLE001
        print(f"no smoke results: {e}")
        return 1
    failed = [r for r in data["results"] if not r["ok"]]
    for r in data["results"]:
        print(f"{'PASS' if r['ok'] else 'FAIL'} {r['step']}: {r['detail']}")
    print(f"\n{len(data['results']) - len(failed)}/{len(data['results'])} steps passed")
    return 1 if failed else 0


def main() -> int:
    if "--evaluate-only" in sys.argv:
        return evaluate_only()
    H = {"User-Agent": "aegis-prod-smoke/1.0"}
    c = httpx.Client(base_url=BASE, headers=H, timeout=90, follow_redirects=True)

    # 1. health
    r = c.get("/api/health")
    h = r.json() if r.status_code == 200 else {}
    step("health", r.status_code == 200 and h.get("status") == "ok",
         f"status={r.status_code} db={h.get('database_engine')} "
         f"fallback={h.get('database_fallback')} super_admin={h.get('super_admin_exists')}")

    # 1b. security headers + asset cache busting on the app shell
    # (the ?v=<sha> suffixes are stamped by scripts/vercel_build.sh;
    #  header values mirror vercel.json + the API middleware)
    r = c.get("/app")
    hdr = r.headers
    bust = "/static/js/app.js?v=" in r.text
    sec = (hdr.get("x-content-type-options") == "nosniff"
           and hdr.get("x-frame-options") == "SAMEORIGIN"
           and hdr.get("referrer-policy") == "strict-origin-when-cross-origin"
           and "max-age=" in (hdr.get("strict-transport-security") or ""))
    step("headers_and_busting", r.status_code == 200 and sec and bust,
         f"status={r.status_code} nosniff={hdr.get('x-content-type-options')} "
         f"frame={hdr.get('x-frame-options')} referrer={hdr.get('referrer-policy')} "
         f"hsts={'yes' if hdr.get('strict-transport-security') else 'no'} "
         f"cache_busted={bust}")

    # 0. optional super-admin session for /api/admin/diagnostics on failures
    if SA_EMAIL and SA_PASSWORD:
        r = c.post("/api/auth/login",
                   json={"email": SA_EMAIL, "password": SA_PASSWORD})
        if r.status_code == 200:
            SA["Authorization"] = "Bearer " + r.json()["access_token"]
            print("super-admin session for diagnostics: ok", flush=True)

    # 1. health
    tok = None
    r = c.post("/api/auth/login", json={"email": QA_EMAIL, "password": QA_PASSWORD})
    if r.status_code == 200:
        tok = r.json()["access_token"]
        step("login_probe_account", True, "existing QA account logged in")
    else:
        r = c.post("/api/auth/register", json={
            "email": QA_EMAIL, "full_name": QA_NAME,
            "password": QA_PASSWORD, "role": "user"})
        ok = r.status_code in (200, 201)
        if ok:
            tok = r.json()["access_token"]
        step("register_probe_account", ok,
             f"status={r.status_code} ({'created' if ok else r.text[:120]})")

    # 3. duplicate-signup rejection (idempotent provisioning)
    r = c.post("/api/auth/register", json={
        "email": QA_EMAIL, "full_name": QA_NAME,
        "password": QA_PASSWORD, "role": "user"})
    step("duplicate_signup_rejected", r.status_code in (400, 409, 422),
         f"status={r.status_code}")

    if not tok:
        print(json.dumps(results, indent=2))
        return 1
    A = {"Authorization": f"Bearer {tok}"}

    # 4. profile record exists and is readable (auth/me)
    r = c.get("/api/auth/me", headers=A)
    me = r.json() if r.status_code == 200 else {}
    step("profile_readable", r.status_code == 200 and me.get("email") == QA_EMAIL,
         f"status={r.status_code} role={me.get('role')} name={me.get('full_name')!r}")

    # 5. project creation (idempotent: reuse the probe project if it exists)
    r = c.post("/api/projects", headers=A,
               json={"name": "QA Smoke Project", "language": "python",
                     "description": "Automated production smoke test"})
    pid = r.json().get("id") if r.status_code in (200, 201) else None
    if pid is None:
        mine = c.get("/api/projects", headers=A).json()
        pid = next((p["id"] for p in mine
                    if p["name"] == "QA Smoke Project"), None)
    step("project_create", pid is not None,
         f"status={r.status_code} id={pid} (reused={r.status_code == 409})")

    # 6. snippet scan with findings
    r = c.post("/api/scans/snippet", headers=A,
               json={"code": VULN, "filename": "smoke.py", "language": "python",
                     "project_id": pid})
    scan_ok = r.status_code in (200, 201)
    n_findings = len(r.json().get("findings", [])) if scan_ok else 0
    step("snippet_scan", scan_ok and n_findings > 0,
         f"status={r.status_code} findings={n_findings}", c=c)

    # 7. ZIP upload with findings
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("app/billing.py", VULN)
        zf.writestr("app/util.py", "def add(a, b):\n    return a + b\n")
        zf.writestr("README.md", "# qa smoke\n")
    r = c.post("/api/scans/upload", headers=A,
               files={"file": ("qa-smoke.zip", buf, "application/zip")})
    zip_ok = r.status_code in (200, 201)
    zf_scan = r.json() if zip_ok else {}
    step("zip_upload", zip_ok and len(zf_scan.get("findings", [])) > 0,
         f"status={r.status_code} files_scanned={zf_scan.get('files_scanned')} "
         f"findings={len(zf_scan.get('findings', []))}", c=c)

    # 8. report generation (HTML) — POST /api/scans/{scan_id}/reports
    r = (c.post(f"/api/scans/{zf_scan.get('id')}/reports", headers=A,
                json={"format": "html"})
         if zip_ok else httpx.Response(500, request=None))
    step("report_generate", r.status_code in (200, 201),
         f"status={r.status_code} {r.text[:100]}", c=c)

    # 9. findings listing (the optimized endpoint)
    r = c.get("/api/findings?limit=10", headers=A)
    step("findings_endpoint", r.status_code == 200 and len(r.json()) > 0,
         f"status={r.status_code} rows={len(r.json()) if r.status_code == 200 else '-'}")

    # 10. dashboard stats (SQL aggregation path)
    r = c.get("/api/stats", headers=A)
    s = r.json() if r.status_code == 200 else {}
    step("dashboard_stats", r.status_code == 200 and s.get("total_scans", 0) >= 2,
         f"status={r.status_code} total_scans={s.get('total_scans')} "
         f"by_severity={s.get('by_severity')}")

    os.makedirs("results", exist_ok=True)
    with open("results/prod_smoke.json", "w") as fh:
        json.dump({"base": BASE, "time": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                       time.gmtime()),
                   "results": results}, fh, indent=2)
    failed = [r for r in results if not r["ok"]]
    print(f"\n{len(results) - len(failed)}/{len(results)} steps passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
