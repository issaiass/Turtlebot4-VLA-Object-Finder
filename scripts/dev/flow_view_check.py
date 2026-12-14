#!/usr/bin/env python3
"""Plan section 12: the flow graph, the handoff strip and the replay, in the real page on a mock robot.

A mission is made, planned, approved and run through the page; on the way the handoff strip, the node shapes and the
replay are checked, and two screenshots are taken. Run: PYTHONPATH=src/vlm_nav python3 this_file [--shots DIR]
"""
import argparse
import glob
import json
import os
import pathlib
import sys

from playwright.sync_api import sync_playwright

sys.path[:0] = [str(pathlib.Path(__file__).resolve().parent)]
from a11y_audit import PIN, PORT, serve  # noqa: E402
from vlm_nav import privacy  # noqa: E402

privacy.find_faces = lambda image: []  # the mock mission takes photos; this checks the page, not face blurring


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--shots", default="")
    args = parser.parse_args()
    serve()
    base = f"http://127.0.0.1:{PORT}/"
    chrome = glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome"))[0]
    checks = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=chrome)
        page = browser.new_page(viewport={"width": 390, "height": 900})
        page.goto(base)
        page.fill("#pin", PIN)
        page.click("#login-form button")
        page.wait_for_selector("#app:not([hidden])")
        page.fill("#text", "check aisle A and the dock")
        page.click("#compose button[type=submit]")
        page.wait_for_selector("#handoff:not([hidden])", timeout=15000)
        checks["handoff_text"] = page.inner_text("#handoff-text")
        checks["approve_node_is_diamond"] = page.evaluate(
            "!!document.querySelector('#flow rect.node.wait[transform^=\"rotate(45\"]')")
        checks["waiting_label_in_graph"] = "waiting for you" in (page.text_content("#flow") or "")
        checks["screen_reader_list"] = page.eval_on_selector_all("#flow-text li", "els => els.map(e => e.textContent)")
        if args.shots:
            page.locator("#flow").scroll_into_view_if_needed()
            page.screenshot(path=f"{args.shots}/flow_handoff.png", full_page=False)
        page.click("#handoff-approve")
        page.wait_for_function("document.getElementById('mission-state').textContent.includes('running')",
                               timeout=15000)
        checks["handoff_hidden_after_answer"] = page.is_hidden("#handoff")
        page.click("#run")
        page.wait_for_function("document.getElementById('mission-state').textContent.includes('done')",
                               timeout=60000)
        live = page.evaluate("fetch('/api/missions/' + window.missionView.mission().id + '/events?since=0')"
                             ".then(r => r.text())").strip().splitlines()
        page.click("#replay-load")
        page.wait_for_selector("#replay-pick:not([hidden])")
        checks["stored_missions"] = page.locator("#replay-select option").count()
        page.click("#replay-open")
        page.wait_for_selector("#replay-view:not([hidden])")
        checks["replay_starts_empty"] = page.locator("#replay-timeline li").count() == 0
        checks["slider_max_is_event_count"] = int(page.get_attribute("#replay-slider", "max")) == len(live)
        page.click("#replay-next")
        page.click("#replay-next")
        checks["after_two_events"] = page.inner_text("#replay-step")
        page.fill("#replay-slider", str(len(live)))
        page.dispatch_event("#replay-slider", "input")
        checks["replay_lines"] = page.locator("#replay-timeline li").count()
        checks["live_events"] = len(live)
        checks["replay_matches_live"] = page.locator("#replay-timeline li").count() == len(live)
        texts = "els => els.map(e => e.textContent)"
        checks["replay_graph_at_end"] = page.eval_on_selector_all("#replay-flow-text li", texts)
        checks["live_graph_at_end"] = page.eval_on_selector_all("#flow-text li", texts)
        checks["buttons_at_end"] = {"next_disabled": page.is_disabled("#replay-next"),
                                    "prev_disabled": page.is_disabled("#replay-prev")}
        if args.shots:
            page.locator("#replay-card").scroll_into_view_if_needed()
            page.screenshot(path=f"{args.shots}/flow_replay.png", full_page=False)
        browser.close()
    print(json.dumps(checks, indent=1))


if __name__ == "__main__":
    main()
