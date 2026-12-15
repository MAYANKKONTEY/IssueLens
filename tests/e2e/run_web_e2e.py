"""Browser end-to-end check for the in-browser (stlite / GitHub Pages) build.

Usage:  python tests/e2e/run_web_e2e.py [--live-github] [--screenshots DIR] [--url URL]

Builds the static site, serves it locally (or, with --url, uses an already deployed copy such
as https://mayankkontey.github.io/IssueLens/), and drives Chromium:
  1. the app boots inside the browser (Pyodide) with no Python exception;
  2. a demo sample renders all result tabs (no network needed beyond the CDN);
  3. with --live-github, a real public issue is analyzed straight from the
     browser against api.github.com (uses the anonymous 60 req/h quota).

Set E2E_RELAY_PYPI=1 in sandboxes where the browser cannot reach PyPI directly:
PyPI downloads are then fetched by Python and handed to the browser.
"""

from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BOOT_TIMEOUT_S = 240


def free_port() -> int:
    with closing(socket.socket()) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live-github", action="store_true")
    ap.add_argument("--screenshots", default="")
    ap.add_argument("--url", default="", help="test this deployed site instead of a local build")
    args = ap.parse_args()
    shots = Path(args.screenshots) if args.screenshots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)

    failures: list[str] = []

    def check(cond: bool, msg: str) -> None:
        print(("PASS " if cond else "FAIL ") + msg, flush=True)
        if not cond:
            failures.append(msg)

    server = None
    if args.url:
        base = args.url if args.url.endswith("/") else args.url + "/"
        import requests

        try:
            status = requests.get(base, timeout=30).status_code
        except requests.RequestException as exc:
            status = f"unreachable ({type(exc).__name__})"
        check(status == 200, f"{base} answers HTTP 200 (got {status})")
        if status != 200:
            print(f"\n{len(failures)} failure(s)")
            return 1
    else:
        site = Path(tempfile.mkdtemp(prefix="issuelens_site_"))
        subprocess.run([sys.executable, str(ROOT / "scripts" / "build_web.py"), str(site)], check=True)
        port = free_port()
        base = f"http://127.0.0.1:{port}/"
        server = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "-d", str(site),
                                   "-b", "127.0.0.1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    try:
        time.sleep(0.8)
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            # PLAYWRIGHT_CHROMIUM_EXECUTABLE lets you use an already-installed Chrome/Chromium
            # instead of the build `playwright install` downloads.
            exe = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or None
            browser = p.chromium.launch(executable_path=exe)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            errors: list[str] = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            if os.environ.get("E2E_RELAY_PYPI") == "1":
                import requests

                def relay(route):
                    r = requests.get(route.request.url, timeout=120)
                    route.fulfill(status=r.status_code, body=r.content, headers={
                        "content-type": r.headers.get("content-type", "application/octet-stream"),
                        "access-control-allow-origin": "*"})

                page.route("https://pypi.org/**", relay)
                page.route("https://files.pythonhosted.org/**", relay)

            def text() -> str:
                try:
                    return page.locator("#root").inner_text(timeout=2000)
                except Exception:
                    return ""

            def crashed() -> bool:
                return page.locator("[data-testid='stException']").count() > 0 or "Error during booting" in text()

            def wait_for(pred, timeout_s: float) -> bool:
                deadline = time.time() + timeout_s
                while time.time() < deadline:
                    if pred() or crashed():
                        return pred()
                    page.wait_for_timeout(500)
                return False

            t0 = time.time()
            page.goto(base)
            booted = wait_for(lambda: "How to use IssueLens" in text(), BOOT_TIMEOUT_S)
            check(booted and not crashed(), f"app boots in the browser ({time.time() - t0:.0f}s)")
            if not booted:
                print(text()[-2000:])
            check(page.locator("#boot").count() == 0, "loading splash is removed after boot")
            if shots:
                page.screenshot(path=str(shots / "web_01_home.png"), full_page=True)

            if booted:
                page.get_by_role("button", name="pallets/flask#5000").click()
                ok = wait_for(lambda: "Files & Evidence" in text(), 60)
                check(ok and not crashed(), "demo sample renders results")
                tabs = page.locator("[data-baseweb='tab']")
                for i in range(tabs.count()):
                    tabs.nth(i).click()
                    page.wait_for_timeout(300)
                check(not crashed(), "every tab renders without exception")
                if shots:
                    page.screenshot(path=str(shots / "web_02_demo.png"), full_page=True)

                # Deep link, as the Chrome extension and the Action comment build it.
                page.goto(f"{base}?issue=https%3A%2F%2Fgithub.com%2Fpallets%2Fflask%2Fissues%2F5000&demo=1")
                ok = wait_for(lambda: "Files & Evidence" in text(), BOOT_TIMEOUT_S)
                check(ok and not crashed(), "?issue= deep link opens the guide in the browser build")

                # A repository link lists its open issues (GitHub answered by a stub, so the
                # check needs no network and no quota): beginner issues first, no pull requests.
                def fake_github(route):
                    url = route.request.url.split("?", 1)[0].rstrip("/")
                    issue = {"state": "open", "comments": 0, "user": {"login": "octo"}}
                    if url.endswith("/repos/acme/widgets"):
                        body = {"full_name": "acme/widgets", "name": "widgets", "default_branch": "main",
                                "html_url": "https://github.com/acme/widgets", "private": False}
                    elif url.endswith("/repos/acme/widgets/issues"):
                        body = [dict(issue, number=3, title="Speed up rendering", labels=[]),
                                dict(issue, number=2, title="Add themes", labels=[], pull_request={"url": "x"}),
                                dict(issue, number=1, title="Fix the empty config crash",
                                     labels=[{"name": "good first issue"}])]
                    else:
                        body = {"message": "Not Found"}
                    route.fulfill(status=404 if "message" in body else 200, json=body,
                                  headers={"access-control-allow-origin": "*"})

                page.route("https://api.github.com/repos/acme/widgets**", fake_github)
                box = page.locator("input[type='text']").first
                box.fill("https://github.com/acme/widgets")
                box.press("Enter")
                ok = wait_for(lambda: "Pick an open issue" in text(), 60)
                body_text = text()
                check(ok and not crashed() and body_text.find("Fix the empty config crash")
                      < body_text.find("Speed up rendering") and "Add themes" not in body_text,
                      "repository link lists its open issues, beginner-friendly first")
                if shots:
                    page.screenshot(path=str(shots / "web_03_repo_picker.png"), full_page=True)
                page.unroute("https://api.github.com/repos/acme/widgets**")

                if args.live_github:
                    box = page.locator("input[type='text']").first
                    box.fill("https://github.com/pallets/click/issues/2000")
                    box.press("Enter")
                    ok = wait_for(lambda: "Inconsistent display of default values" in text()
                                  and "Analysis ready" in text(), 90)
                    check(ok and not crashed(), "live GitHub issue analyzed from the browser")
                    if shots:
                        page.screenshot(path=str(shots / "web_04_live.png"), full_page=True)

            check(not errors, f"no JS page errors {errors[:3]}")
            browser.close()
    finally:
        if server:
            server.terminate()

    print(f"\n{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
