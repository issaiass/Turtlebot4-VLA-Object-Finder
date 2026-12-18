"""Plan 38-L.4: how long after an event is logged does the operator page show it? With polling and with the stream.

Drives the real page in Chromium against the real gateway on the mock robot (the browser tests' setup). The test adds a
mission event at random moments; the page notes the time it takes each one (the `missionevent` the page dispatches for
each event it shows). Gateway and browser are on one machine, so one clock times both ends.

  PYTHONPATH=src/vlm_nav python scripts/dev/stream_delay.py [EVENTS] [OUT.json]
"""
import json
import pathlib
import random
import statistics
import sys
import tempfile
import time

sys.path = [str(pathlib.Path(__file__).resolve().parents[2] / "src/vlm_nav/test/e2e"), *sys.path]
from e2e_support import Gateway, _chromium, sign_in  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

NOTE = """
window.__arrived = {};
document.addEventListener('missionevent', (e) => { window.__arrived[e.detail.seq] = Date.now(); });
"""


def measure(browser, tmp, events, stream):
    server = Gateway(pathlib.Path(tmp))
    page = browser.new_context(viewport={"width": 390, "height": 900}).new_page()
    page.add_init_script(NOTE)
    if not stream:
        page.route("**/api/stream*", lambda route: route.abort())
    sign_in(page, server.url)
    page.fill("#text", "check aisle A and the dock")
    page.click("#compose button[type=submit]")
    page.wait_for_selector("#route-card:not([hidden])")
    page.click("#approve")
    page.wait_for_function("document.getElementById('mission-state').textContent.includes('running')")
    page.wait_for_timeout(3000)  # the stream is open, or the poll has settled
    mission = next(iter(server.service.missions.values()))
    rng, sent = random.Random(7), {}
    for number in range(events):
        time.sleep(rng.uniform(a=0.2, b=1.6))  # events come at moments the page cannot predict
        event = mission.log.append("note", {"n": number})
        sent[event.seq] = time.time() * 1000
    page.wait_for_timeout(2500)
    arrived = page.evaluate("window.__arrived")
    delays = sorted(arrived[str(seq)] - at for seq, at in sent.items() if str(seq) in arrived)
    missing = len(sent) - len(delays)
    server.stop()
    page.context.close()
    return {
        "events": events, "shown": len(delays), "missing": missing,
        "median_ms": round(statistics.median(delays)), "p95_ms": round(delays[int(len(delays) * 0.95) - 1]),
        "max_ms": round(delays[-1]), "min_ms": round(delays[0]),
    }


def main():
    events = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    out = {}
    with sync_playwright() as playwright, tempfile.TemporaryDirectory() as tmp:
        browser = playwright.chromium.launch(executable_path=_chromium(playwright))
        for name, stream in (("polling", False), ("stream", True)):
            folder = pathlib.Path(tmp) / name
            folder.mkdir()
            out[name] = measure(browser, folder, events, stream)
            print(name, json.dumps(out[name]), flush=True)
        browser.close()
    if len(sys.argv) > 2:
        pathlib.Path(sys.argv[2]).write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
