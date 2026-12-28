"""Disposable live-stack smoke: Chromium + React + FastAPI + PostgreSQL + MinIO.
No real client credentials or website changes. Requires the staging-smoke workflow.

The admin is driven entirely by WE main (modules.manifest.json). In CI there is
no WE_REPO_TOKEN, so the WE repo (private) is unreachable and /api/modules is an
empty list -- that is expected here. This smoke therefore verifies the admin
shell, the WE-main-driven structure (Modules / Other / Leads), and the Leads
flow, rather than module page CRUD (which needs WE main and is covered by the
backend unit tests).
"""
from pathlib import Path
import os
import httpx
from playwright.sync_api import sync_playwright, expect

ROOT = "http://127.0.0.1:5173"
API = "http://127.0.0.1:8000"
OUT = Path("qa/artifacts")
OUT.mkdir(exist_ok=True, parents=True)


def api_json(method, path, token, **kwargs):
    r = httpx.request(method, API + path, headers={"Authorization": f"Bearer {token}"}, timeout=20, **kwargs)
    assert r.status_code < 400, f"{method} {path}: {r.status_code} {r.text[:600]}"
    return r.json()


def run():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        js_errors = []
        page.on("pageerror", lambda err: js_errors.append(str(err)))
        page.on("dialog", lambda dialog: dialog.accept())

        # --- Login screen (username-or-email, show/hide password) ---
        page.goto(ROOT, wait_until="domcontentloaded")
        expect(page.get_by_role("heading", name="Welcome back.")).to_be_visible()
        identifier = page.get_by_label("Username or email")
        expect(identifier).to_have_attribute("type", "text")
        identifier.fill("admin")
        assert identifier.evaluate("(el) => el.checkValidity()"), "Username must not trigger email validation"
        page.get_by_placeholder("Your password").fill(os.environ["ADMIN_PASSWORD"])
        page.get_by_role("button", name="Show password").click()
        expect(page.locator("#login-password")).to_have_attribute("type", "text")
        page.get_by_role("button", name="Hide password").click()
        expect(page.locator("#login-password")).to_have_attribute("type", "password")
        page.screenshot(path=str(OUT / "00_login_screen.png"))
        identifier.fill(os.environ["ADMIN_EMAIL"])
        page.get_by_role("button", name="Sign in").click()

        # --- New admin lands on the WE-main module system ---
        expect(page.get_by_role("heading", name="Modules", exact=True)).to_be_visible(timeout=15000)
        assert page.locator(".category-shell .topbar").is_hidden(), "Redundant account breadcrumb bar must be hidden"

        # Sidebar groups come straight from WE main: Modules / Other / Leads.
        for label in ("Modules", "Other", "Leads"):
            assert page.locator(".category-sidebar .side-label").filter(has_text=label).count() >= 1, \
                f"Sidebar must show the '{label}' group"
        # Legacy content nav (Category/Solution/.../Templates) must be gone.
        for gone in ("Templates", "Shared Components"):
            assert page.locator(".navigation").get_by_role("button", name=gone, exact=True).count() == 0, \
                f"Legacy nav '{gone}' must not be present"
        page.screenshot(path=str(OUT / "01_admin_modules.png"))

        # --- Leads flow (unchanged panel) ---
        page.locator(".navigation").get_by_role("button", name="Leads", exact=True).click()
        expect(page.get_by_role("heading", name="Leads", exact=True)).to_be_visible()
        assert page.get_by_role("tab", name="Spam", exact=True).count() == 0, "Spam filter must be hidden"
        assert page.locator(".we-leads-filters").get_by_role("tab").count() == 5
        page.screenshot(path=str(OUT / "02_leads.png"))

        # --- API: definitions are served (empty list is valid when WE main has no token in CI) ---
        token = httpx.post(API + "/api/auth/login",
                           json={"email": os.environ["ADMIN_EMAIL"], "password": os.environ["ADMIN_PASSWORD"]}).json()["access_token"]
        mods = api_json("GET", "/api/modules", token)
        assert isinstance(mods, list), "/api/modules must return a list"
        for m in mods:
            assert "singleton" in m, "each module spec must carry the WE-main singleton flag"

        assert not js_errors, f"JavaScript page errors: {js_errors}"
        browser.close()
        print("PASS real browser: login, WE-main module admin (Modules/Other/Leads), Leads flow, modules API")


if __name__ == "__main__":
    run()
