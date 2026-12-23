"""Live-site browser verification: landing renders, app boots, demo login,
zero console errors. Screenshots to /home/user/ui_evidence_live/."""
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = os.environ.get("BASE_URL", "https://aegisreview-ai.vercel.app")
OUT = Path(os.environ.get("SHOT_DIR", "ui_evidence_live"))
OUT.mkdir(parents=True, exist_ok=True)
errors = []
results = []


def check(name, cond, detail=""):
    results.append((name, cond))
    print(("PASS " if cond else "FAIL ") + name + (f" [{detail}]" if not cond else ""))


with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.add_init_script("try { localStorage.setItem('aegis.welcomed', '1'); } catch (e) {}")
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))

    # --- landing ---
    page.goto(BASE + "/", wait_until="networkidle", timeout=60000)
    check("landing title", "AegisReview" in page.title(), page.title())
    check("landing hero visible", page.locator("h1").first.is_visible())
    page.screenshot(path=str(OUT / "01-landing.png"), full_page=False)

    # --- app shell + demo login ---
    page.goto(BASE + "/app", wait_until="networkidle", timeout=60000)
    check("auth screen shown", page.locator("#auth-screen").is_visible())
    page.fill("#auth-email", "demo@aegis.dev")
    page.fill("#auth-password", "aegis-demo-2024")
    page.click("#auth-submit")
    page.wait_for_timeout(2500)
    check("demo login → session", page.locator("#logout").is_visible())
    page.screenshot(path=str(OUT / "02-dashboard.png"))

    # --- scan view ---
    try:
        page.locator('[data-view="scan"]').first.click(timeout=4000)
        page.wait_for_timeout(1500)
        page.screenshot(path=str(OUT / "03-scan.png"))
        check("scan view opens", True)
    except Exception as exc:
        check("scan view opens", False, str(exc)[:120])

    browser.close()

real_errors = [e for e in errors if "favicon" not in e.lower()]
check("zero console errors", not real_errors, "; ".join(real_errors[:3])[:200])

fails = [n for n, ok in results if not ok]
print(f"== {len(results) - len(fails)}/{len(results)} passed, {len(real_errors)} console errors ==")
sys.exit(1 if fails else 0)
