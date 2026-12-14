"""Browser check for the Chrome extension: load it unpacked and drive fake GitHub pages.

Usage:  python tests/e2e/run_extension_e2e.py [--screenshots DIR]

github.com is served from canned HTML through Playwright routing, so no network is needed.
Checks: the button appears only on issue pages, links to the right deep link, follows
in-page (Turbo-style) navigation, and the options page validates and saves the app URL.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[2]
EXT = ROOT / "extension"
DEFAULT_APP = "https://mayankkontey.github.io/IssueLens/"

PAGE = """<!doctype html><html><head><title>{title}</title></head>
<body><h1>{title}</h1>
<a id="next" href="/acme/widgets/issues/7">next issue</a>
<script>
  // Mimic GitHub's Turbo navigation: change the URL without a page load.
  document.getElementById('next').addEventListener('click', (e) => {{
    e.preventDefault();
    history.pushState({{}}, '', e.target.getAttribute('href'));
    document.dispatchEvent(new Event('turbo:load'));
  }});
</script></body></html>"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--screenshots", default="")
    args = ap.parse_args()
    shots = Path(args.screenshots) if args.screenshots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    failures: list[str] = []

    def check(cond: bool, msg: str) -> None:
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            failures.append(msg)

    from playwright.sync_api import sync_playwright

    with sync_playwright() as p, tempfile.TemporaryDirectory() as profile:
        # Extensions need the full Chromium build: the default headless shell cannot load them.
        exe = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or None
        launch = {"executable_path": exe} if exe else {"channel": "chromium"}
        ctx = p.chromium.launch_persistent_context(
            profile, headless=True, viewport={"width": 1280, "height": 800}, **launch,
            args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"])
        try:
            ctx.route("https://github.com/**", lambda route: route.fulfill(
                status=200, content_type="text/html",
                body=PAGE.format(title=urlparse(route.request.url).path)))

            page = ctx.new_page()
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            button = page.locator("#issuelens-ext-root a")

            def href() -> str:
                button.wait_for(state="attached", timeout=5000)
                return button.get_attribute("href") or ""

            def issue_param(link: str) -> str:
                return parse_qs(urlparse(link).query).get("issue", [""])[0]

            page.goto("https://github.com/pallets/flask/issues/5000")
            link = href()
            check(link.startswith(DEFAULT_APP) and issue_param(link) == "https://github.com/pallets/flask/issues/5000",
                  f"button links to the hosted app with the issue ({link})")
            check(button.get_attribute("target") == "_blank" and "noopener" in (button.get_attribute("rel") or ""),
                  "link opens in a new tab with rel=noopener")
            check(button.is_visible() and "Open guide in IssueLens" in button.inner_text(), "button is visible and labeled")
            if shots:
                page.screenshot(path=str(shots / "ext_01_issue.png"))

            page.click("#next")
            page.wait_for_timeout(300)
            check(issue_param(href()) == "https://github.com/acme/widgets/issues/7",
                  "button follows in-page (Turbo) navigation")
            check(page.locator("#issuelens-ext-root").count() == 1, "only one button after navigation")

            for path in ("/pallets/flask/pull/5000", "/pallets/flask/issues", "/pallets/flask", "/orgs/acme/issues/3"):
                page.goto("https://github.com" + path)
                page.wait_for_timeout(400)
                check(page.locator("#issuelens-ext-root").count() == 0, f"no button on {path}")

            # Sync Playwright only handles events inside its own calls, so wait with wait_for_event
            # (a time.sleep loop would never see the worker register).
            worker = ctx.service_workers[0] if ctx.service_workers else None
            if worker is None:
                try:
                    worker = ctx.wait_for_event("serviceworker", timeout=30_000)
                except Exception as exc:  # noqa: BLE001
                    print(f"no service worker: {exc}")
            check(worker is not None, "extension service worker starts")
            if worker is None:
                print(f"\n{len(failures)} failure(s)")
                return 1
            ext_id = urlparse(worker.url).hostname

            # Options page: invalid URL is refused, a valid one is saved and used.
            opts = ctx.new_page()
            opts.goto(f"chrome-extension://{ext_id}/options.html")
            check(DEFAULT_APP in opts.inner_text("#default-url"), "options page shows the default app URL")
            opts.check("input[value='custom']")
            opts.fill("#custom-url", "http://example.com/")
            opts.click("button[type='submit']")
            check("https://" in opts.inner_text("#status"), "plain-http URL is refused with a clear message")
            opts.fill("#custom-url", "https://my-issuelens.streamlit.app")
            opts.click("button[type='submit']")
            opts.wait_for_function("document.getElementById('status').textContent === 'Saved.'")
            check(True, "valid custom URL saved")
            if shots:
                opts.screenshot(path=str(shots / "ext_02_options.png"))

            page.goto("https://github.com/pallets/flask/issues/5000")
            page.wait_for_function(
                "() => (document.querySelector('#issuelens-ext-root')?.shadowRoot.querySelector('a')?.href || '')"
                ".startsWith('https://my-issuelens.streamlit.app/')", timeout=5000)
            check(issue_param(href()) == "https://github.com/pallets/flask/issues/5000", "button uses the saved app URL")

            opts.uncheck("#show-button")
            opts.click("button[type='submit']")
            page.wait_for_timeout(600)
            check(page.locator("#issuelens-ext-root").count() == 0, "turning the button off removes it live")

            check(not errors, f"no page errors {errors[:3]}")
        finally:
            ctx.close()

    print(f"\n{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
