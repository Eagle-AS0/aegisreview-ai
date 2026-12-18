"""Four-role dashboard verification (Playwright).

Usage: BASE_URL=http://127.0.0.1:8000 SHOT_DIR=ui_evidence python deploy/role_smoke.py

Checks per role: login → role home URL, exact sidebar items, cross-role URL
guard (changing the path cannot escape RBAC), zero console errors.
Screenshots land in /home/user/ui_evidence_roles/.
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("BASE_URL", "http://127.0.0.1:8000")
OUT = Path(os.environ.get("SHOT_DIR", "ui_evidence"))
OUT.mkdir(parents=True, exist_ok=True)
PW = "SmokeTest123!"

results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  [{detail}]"))


def api(path, method="GET", body=None, token=None):
    req = urllib.request.Request(BASE + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"{}")


# ---- provision role accounts ------------------------------------------- #
admin = api("/api/auth/login", "POST", {"email": "demo@aegis.dev",
                                        "password": "aegis-demo-2024"})
admin_h = admin["access_token"]

accounts = {}
for role in ("user", "developer", "support"):
    email = f"smoke-{role}@example.com"
    try:
        acc = api("/api/auth/register", "POST",
                  {"email": email, "full_name": f"Smoke {role}", "password": PW})
    except Exception:
        acc = api("/api/auth/login", "POST", {"email": email, "password": PW})
    if role != "user":
        api(f"/api/admin/users/{acc['user']['id']}", "PATCH",
            {"role": role}, token=admin_h)
        acc = api("/api/auth/login", "POST", {"email": email, "password": PW})
    accounts[role] = acc["access_token"]
    print(f"prepared {role}: {email}")

EXPECT_NAV = {
    "admin": ["admin", "dashboard", "scan", "findings", "projects", "tickets", "rules", "api", "help"],
    "user": ["dashboard", "scan", "findings", "projects", "reports", "tickets", "rules", "api", "help"],
    "developer": ["developer", "projects", "findings", "tickets", "rules", "api", "help"],
    "support": ["support", "tickets", "notifications", "rules", "api", "help"],
}
HOME = {"admin": "/app/admin", "user": "/app/overview",
        "developer": "/app/developer", "support": "/app/support"}
FORBIDDEN = {
    "user": ["/app/admin", "/app/developer", "/app/support"],
    "developer": ["/app/admin", "/app/support"],
    "support": ["/app/admin", "/app/developer"],
    "admin": ["/app/developer", "/app/support"],
}
CROSS_HOME = {"user": "/app/overview", "developer": "/app/developer",
              "support": "/app/support", "admin": "/app/admin"}
EMAILS = {"admin": "demo@aegis.dev", "user": "smoke-user@example.com",
          "developer": "smoke-developer@example.com", "support": "smoke-support@example.com"}
SHOTS = {"admin": "01-admin", "user": "02-user",
         "developer": "03-developer", "support": "04-support"}

with sync_playwright() as p:
    browser = p.chromium.launch()
    for role in ("admin", "user", "developer", "support"):
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        ctx.add_init_script("try { localStorage.setItem('aegis.welcomed', '1'); } catch (e) {}")
        page = ctx.new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text)
                if m.type == "error" and "favicon" not in m.text.lower() else None)
        page.on("pageerror", lambda e: errors.append(str(e)))

        page.goto(BASE + "/app", wait_until="domcontentloaded", timeout=30000)
        page.wait_for_selector("#auth-screen", state="visible", timeout=15000)
        page.fill("#auth-email", EMAILS[role])
        page.fill("#auth-password", PW if role != "admin" else "aegis-demo-2024")
        page.click("#auth-submit")
        page.wait_for_selector("#logout", state="visible", timeout=15000)
        page.wait_for_function(f"location.pathname === '{HOME[role]}'", timeout=10000)
        check(f"{role}: lands on {HOME[role]}", page.url.endswith(HOME[role]), page.url)

        page.wait_for_selector("#view .panel, #view .empty, #view .stat", timeout=15000)
        page.wait_for_timeout(900)  # let async panels finish
        nav = page.eval_on_selector_all(
            "#rail-nav .nav-item", "els => els.map(e => e.dataset.view)")
        check(f"{role}: sidebar items", nav == EXPECT_NAV[role], f"got {nav}")

        # cross-role URL guard
        for bad in FORBIDDEN[role]:
            page.goto(BASE + bad, wait_until="domcontentloaded")
            page.wait_for_function(
                f"location.pathname === '{CROSS_HOME[role]}'", timeout=10000)
        check(f"{role}: URL guard redirects {len(FORBIDDEN[role])} cross-role paths",
              page.url.endswith(CROSS_HOME[role]), page.url)

        # re-check nav after hard reload (rail rebuilds from scratch)
        page.reload(wait_until="domcontentloaded")
        page.wait_for_selector("#rail-nav .nav-item", timeout=10000)
        nav2 = page.eval_on_selector_all(
            "#rail-nav .nav-item", "els => els.map(e => e.dataset.view)")
        check(f"{role}: rail survives reload", nav2 == EXPECT_NAV[role], f"got {nav2}")

        page.goto(BASE + HOME[role], wait_until="domcontentloaded")
        page.wait_for_selector("#view .panel, #view .empty, #view .stat", timeout=15000)
        page.wait_for_timeout(1200)
        page.screenshot(path=str(OUT / f"{SHOTS[role]}.png"))
        real = [e for e in errors if "fonts.googleapis" not in e and "fonts.gstatic" not in e]
        check(f"{role}: zero console errors", not real, "; ".join(real[:3])[:200])
        ctx.close()
    browser.close()

fails = [n for n, ok in results if not ok]
print(f"== {len(results) - len(fails)}/{len(results)} passed ==")
sys.exit(1 if fails else 0)
