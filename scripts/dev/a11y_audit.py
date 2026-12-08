#!/usr/bin/env python3
"""Accessibility check of the web page on a mock robot (plan task 27-A.1). Own checks, not a full WCAG audit.

Runs scripts/dev/a11y_audit.js on every tab at 320 and 1280 px, in light and dark mode, and prints the findings.
Needs Playwright with Chromium (set CHROMIUM to the browser binary). Run: PYTHONPATH=src/vlm_nav python3 this_file
"""
import glob
import json
import os
import pathlib
import tempfile
import threading
import time

from playwright.sync_api import sync_playwright

from vlm_nav.auth import hash_pin
from vlm_nav.gateway import create_app
from vlm_nav.mission_service import MissionService, MockExecutor
from vlm_nav.settings import Settings

HERE = pathlib.Path(__file__).resolve().parent
WEB = HERE.parents[1] / "src" / "vlm_nav_web" / "web"
PIN = "482913"
PORT = 8770
ZONES = [("aisle A", (1.0, 0.0, 0.0)), ("dock", (-3.0, -1.0, 0.0))]
SIZES = {"phone": {"width": 320, "height": 700}, "desktop": {"width": 1280, "height": 900}}


def serve():
    tmp = pathlib.Path(tempfile.mkdtemp())
    executor = MockExecutor([z for z, _ in ZONES], scene={}, photo_dir=tmp / "p")
    app = create_app(
        MissionService(tmp, executor), Settings(tmp / "s.json"), hash_pin(PIN), ZONES, report_dir=tmp / "r",
        web_root=WEB, enforce_lan=False, background=False,
    )
    threading.Thread(target=lambda: app.run(port=PORT, threaded=True), daemon=True).start()
    time.sleep(1.5)


def main():
    serve()
    script = (HERE / "a11y_audit.js").read_text(encoding="utf-8")
    base = f"http://127.0.0.1:{PORT}/"
    default = glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome"))[0]
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM", default))
        for scheme in ("light", "dark"):
            for name, size in SIZES.items():
                page = browser.new_page(viewport=size, color_scheme=scheme)
                page.goto(base)
                page.fill("#pin", PIN)
                page.click("#login-form button")
                page.wait_for_timeout(2000)
                for tab in ("mission", "navigator", "photos"):
                    page.goto(base + "#" + tab)
                    page.wait_for_timeout(3000)
                    found = page.evaluate(script)
                    bad = {k: v for k, v in found.items() if k in ("contrast", "noname", "nolabel", "small", "dupid")}
                    print(scheme, name, tab, "OK" if not any(bad.values()) else json.dumps(bad))
        browser.close()


if __name__ == "__main__":
    main()
