"""Capture real product screenshots for the README (runs in CI where Chrome
is preinstalled — ubuntu-latest images ship google-chrome; Playwright uses
it via channel='chrome', so no browser download is needed).

Boots nothing itself: BASE must point at a running server seeded with
SEED_DEMO=true (demo accounts + vulnerable-app project) and a SUPER_ADMIN
bootstrap. This script seeds extra per-role data via the API (project, scan,
report, ticket, chat message, developer assignment), then drives the real SPA
in Chrome and saves viewport screenshots into ./shots/ as PNG.

Every capture is independent: a failure records a warning instead of killing
the run, but the script exits 1 if fewer than MIN_OK shots succeeded.
"""

from __future__ import annotations

import os
import sys
import time

import httpx

BASE = os.environ.get("BASE", "http://127.0.0.1:8123")
DEMO_PW = "aegis-demo-2024"
OUT = os.environ.get("SHOTS_DIR", "shots")
MIN_OK = int(os.environ.get("MIN_OK", "10"))

os.makedirs(OUT, exist_ok=True)
log = lambda *a: print(*a, flush=True)


def api(method, path, token=None, **kw):
    """Call the API; return parsed JSON on any 2xx, else None (with a warning)."""
    headers = kw.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = httpx.request(method, BASE + path, headers=headers, timeout=60, **kw)
    if not r.is_success:
        log(f"  seed-warn: {method} {path} -> {r.status_code} {r.text[:120]}")
        return None
    try:
        return r.json()
    except Exception:
        return {}


# --------------------------------------------------------------------------- #
# seed per-role data (best effort — screenshots still render as empty states)
# --------------------------------------------------------------------------- #
def seed() -> dict:
    tok = {}
    for name, email in [("admin", "demo@aegis.dev"), ("user", "user@aegis.dev"),
                        ("dev", "developer@aegis.dev"), ("support", "support@aegis.dev")]:
        r = api("POST", "/api/auth/login",
                json={"email": email, "password": DEMO_PW})
        if r:
            tok[name] = r["access_token"]
    r = api("POST", "/api/auth/login",
            json={"email": os.environ["SUPER_ADMIN_EMAIL"],
                  "password": os.environ["SUPER_ADMIN_PASSWORD"]})
    if r:
        tok["super"] = r["access_token"]

    vuln_code = (
        "import sqlite3\n"
        "def find_user(name):\n"
        "    conn = sqlite3.connect('app.db')\n"
        "    cur = conn.cursor()\n"
        "    cur.execute(\"SELECT * FROM users WHERE name = '%s'\" % name)\n"
        "    return cur.fetchall()\n\n"
        "API_TOKEN = 'zx9QkL2vRs7Tm4WdY8Nc1Bf5Hg3Jp6Xa'\n"
        "def run(cmd):\n"
        "    import os\n"
        "    os.system('ls ' + cmd)\n"
    )
    pid = scan_id = None
    if "user" in tok:
        r = api("POST", "/api/projects", token=tok["user"],
                json={"name": "Billing API", "language": "python",
                      "description": "Sample service for the README walkthrough"})
        pid = (r or {}).get("id") or next(
            (p["id"] for p in (api("GET", "/api/projects", token=tok["user"]) or [])
             if p["name"] == "Billing API"), None)
        r = api("POST", "/api/scans/snippet", token=tok["user"],
                json={"code": vuln_code, "filename": "billing.py",
                      "language": "python", "project_id": pid})
        scan_id = (r or {}).get("id")
        if scan_id:
            api("POST", f"/api/scans/{scan_id}/reports", token=tok["user"],
                json={"format": "html"})
    devs = api("GET", "/api/admin/users", token=tok.get("super"))
    dev_id = None
    if devs:
        for u in devs:
            if u["role"] == "developer" and u["email"] == "developer@aegis.dev":
                dev_id = u["id"]
    if pid and dev_id and "super" in tok:
        api("PATCH", f"/api/projects/{pid}", token=tok["super"],
            json={"assigned_to_id": dev_id})
    if pid and "admin" in tok:
        api("POST", f"/api/projects/{pid}/messages", token=tok["admin"],
            json={"body": "I reviewed the billing scan — the SQL finding needs a "
                          "parameterised query. Suggested patch is in the review."})
    if "user" in tok:
        api("POST", "/api/tickets", token=tok["user"],
            json={"subject": "Interpretation help for CMD-001",
                  "message": "Is the command-injection finding exploitable if input "
                             "comes from a trusted scheduler?"})
    if scan_id and "user" in tok:
        api("POST", f"/api/scans/{scan_id}/review-request", token=tok["user"],
            json={"question": "Please verify the SQL injection finding on billing.py"})
    log("seed done")
    return tok


# --------------------------------------------------------------------------- #
# browser captures
# --------------------------------------------------------------------------- #
def main() -> int:
    seed()
    from playwright.sync_api import sync_playwright

    warned = []

    def shot(page, name):
        time.sleep(1.1)  # settle animations/fetches
        page.screenshot(path=f"{OUT}/{name}.png", full_page=False)
        nonlocal_ok[0] += 1
        log(f"  ✓ {name}")

    nonlocal_ok = [0]

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome",
                                     args=["--disable-dev-shm-usage"])
        ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                  device_scale_factor=2)

        def login(email, password):
            page = ctx.new_page()
            page.goto(f"{BASE}/app", wait_until="networkidle")
            if page.evaluate("() => document.querySelector('#auth-screen')?.classList.contains('hide')"):
                page.evaluate("() => localStorage.clear()")
                page.goto(f"{BASE}/app", wait_until="networkidle")
            page.wait_for_selector("#auth-email", timeout=15000)
            page.fill("#auth-email", email)
            page.fill("#auth-password", password)
            page.click("#auth-submit")
            try:
                page.wait_for_function(
                    "() => document.querySelector('#auth-screen')?.classList.contains('hide')",
                    timeout=15000)
            except Exception:
                pass
            return page

        def nav(page, slug):
            page.goto(f"{BASE}/app/{slug}", wait_until="networkidle")

        # 1. login screen (no session)
        page = ctx.new_page()
        try:
            page.goto(f"{BASE}/app", wait_until="networkidle")
            page.wait_for_selector("#auth-email", timeout=15000)
            shot(page, "01-login")
        except Exception as e:
            warned.append(f"01-login: {e}")
        page.close()

        # 2. onboarding wizard (register via the form switch link)
        page = ctx.new_page()
        try:
            page.goto(f"{BASE}/app", wait_until="networkidle")
            page.wait_for_selector("#auth-email", timeout=15000)
            page.click("#auth-switch-link")          # toggle login -> register
            page.wait_for_selector("#auth-name", state="visible", timeout=15000)
            page.fill("#auth-name", "Jordan Poe")
            page.fill("#auth-email", "jordan@shots.dev")
            page.fill("#auth-password", "Sh0ts-Test-Pass!")
            page.fill("#auth-confirm", "Sh0ts-Test-Pass!")
            page.check("#auth-terms")
            page.click("#auth-submit")
            page.wait_for_url("**/app/onboarding**", timeout=20000)
            # first-signin welcome overlay: its only buttons navigate away,
            # so dismiss it the way a user's escape would, then shoot the wizard
            page.wait_for_timeout(600)
            page.evaluate(
                "() => document.querySelectorAll('.welcome-overlay')"
                ".forEach(el => el.remove())")
            shot(page, "02-onboarding")
        except Exception as e:
            warned.append(f"02-onboarding: {e}")
        page.close()

        # 3. user journey (user@aegis.dev)
        page = login("user@aegis.dev", DEMO_PW)
        try:
            nav(page, "dashboard"); page.wait_for_timeout(500); shot(page, "03-user-dashboard")
        except Exception as e:
            warned.append(f"03: {e}")
        for slug, name in [("projects", "04-projects"), ("scan", "05-new-scan"),
                           ("findings", "06-findings"), ("reports", "07-reports"),
                           ("chat", "08-project-chat"), ("tickets", "09-tickets")]:
            try:
                nav(page, slug)
                shot(page, name)
            except Exception as e:
                warned.append(f"{name}: {e}")
        # finding detail: click the first finding row (best effort)
        try:
            nav(page, "findings")
            sel = (".finding-row, .finding-card, [data-finding-id], "
                   "table tbody tr, .list-row")
            el = page.locator(sel).first
            el.wait_for(timeout=8000)
            el.click()
            page.wait_for_timeout(1200)
            shot(page, "10-finding-detail")
        except Exception as e:
            warned.append(f"10-finding-detail: {e}")
        # expand the findings on the open scan result to expose the
        # source→sink data-flow trace, then shoot it
        try:
            for head in page.locator("[data-finding] .finding-head").all():
                try:
                    head.click()
                    page.wait_for_timeout(250)
                except Exception:
                    pass
            trace = page.locator("[data-finding] .trace").first
            trace.wait_for(timeout=8000)
            trace.scroll_into_view_if_needed()
            shot(page, "taint-trace")
        except Exception as e:
            warned.append(f"taint-trace: {e}")
        # repository scan form
        try:
            nav(page, "scan")
            page.click('[data-mode="repo"]')
            shot(page, "repo-form")
        except Exception as e:
            warned.append(f"repo-form: {e}")
        # repository scan result — dogfood: scan this repository itself
        try:
            page.fill("#repo-url", "https://github.com/Eagle-AS0/aegisreview-ai")
            page.click("#run-repo")
            page.wait_for_url("**/app/scan/**", timeout=120000)
            shot(page, "repo-result")
        except Exception as e:
            warned.append(f"repo-result: {e}")
        # light theme (same dashboard, theme toggle)
        try:
            nav(page, "dashboard")
            page.click('[data-theme-set="light"]')
            shot(page, "light-theme")
        except Exception as e:
            warned.append(f"light-theme: {e}")
        try:
            nav(page, "aiprovider")
            shot(page, "11-ai-config")
        except Exception as e:
            warned.append(f"11-ai-config: {e}")
        try:
            nav(page, "profile")
            shot(page, "12-profile")
        except Exception as e:
            warned.append(f"12-profile: {e}")
        page.close()

        # 4. developer workspace (assigned project visible after admin assignment)
        page = login("developer@aegis.dev", DEMO_PW)
        try:
            nav(page, "developer")
            shot(page, "13-developer-dashboard")
        except Exception as e:
            warned.append(f"13: {e}")
        page.close()

        # 5. admin console — demo admin owns ROLE_NAV['admin']; the super admin's
        # home is the shared Overview (allowedViews fallback), which 14 already shows.
        page = login("demo@aegis.dev", DEMO_PW)
        try:
            nav(page, "admin")
            shot(page, "14-admin-console")
        except Exception as e:
            warned.append(f"14: {e}")
        page.close()

        browser.close()

    log(f"\ncaptured {nonlocal_ok[0]} shots; warnings: {len(warned)}")
    for w in warned:
        log(f"  warn: {w}")
    if nonlocal_ok[0] < MIN_OK:
        log("MIN_OK not reached — failing")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
