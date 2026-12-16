"""Plan 39-T.8: voice with a fake microphone, the photo search and replay, and phone width."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from e2e_support import sign_in
from test_e2e_failures import hold_the_microphone
from test_e2e_mission import plan_a_mission, state_is


class Speech(BaseHTTPRequestHandler):
    """A stand-in for the speech service: it keeps what was posted and always hears the same sentence."""

    received = []

    def do_POST(self):
        audio = self.rfile.read(int(self.headers["Content-Length"]))
        self.received.append((self.path, len(audio)))
        body = json.dumps({"text": "check the dock"}).encode()
        self.send_response(code=200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def speech_url():
    Speech.received = []
    server = ThreadingHTTPServer(server_address=("127.0.0.1", 0), RequestHandlerClass=Speech)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def test_speech_fills_the_task_box_and_creates_nothing_by_itself(gateway, new_page, speech_url):
    server = gateway(voice_url=speech_url)
    page = new_page()
    sign_in(page, server.url)
    hold_the_microphone(page)
    page.wait_for_function("document.getElementById('text').value === 'check the dock'")
    assert Speech.received and Speech.received[0][0].startswith("/transcribe") and Speech.received[0][1] > 0
    assert not server.service.missions  # the operator still has to press Create


@pytest.fixture
def finished(gateway, new_page, tmp_path):
    """A page on which one mission has run to the end: (page, server)."""
    server = gateway(robot_photos=tmp_path / "robot-photos")
    page = new_page()
    plan_a_mission(page, server.url)
    page.click("#approve")
    state_is(page, "running")
    page.click("#run")
    state_is(page, "done")
    return page, server


def test_the_photos_tab_lists_the_finished_mission(finished):
    page, _ = finished
    page.click("#tab-link-photos")
    page.get_by_role("button", name="Show missions").click()
    page.locator("#tab-photos").get_by_text("check aisle A and the dock").first.wait_for()


def test_a_photo_search_with_no_words_asks_for_some(finished):
    page, _ = finished
    page.click("#tab-link-photos")
    page.get_by_role("button", name="Search photos").click()
    page.wait_for_function("document.getElementById('photo-note').textContent.includes('Type words or a label')")


def test_replay_shows_the_stored_mission_event_by_event(finished):
    page, _ = finished
    page.click("#replay-load")
    page.wait_for_selector("#replay-pick:not([hidden])")
    page.click("#replay-open")
    page.wait_for_selector("#replay-view:not([hidden])")
    assert page.locator("#replay-timeline li").count() == 0
    events = int(page.get_attribute("#replay-slider", "max"))
    assert events > 2
    page.click("#replay-next")
    page.click("#replay-next")
    assert page.locator("#replay-timeline li").count() == 2
    page.fill("#replay-slider", str(events))
    page.dispatch_event("#replay-slider", "input")
    assert page.locator("#replay-timeline li").count() == events
    assert page.is_disabled("#replay-next")


@pytest.mark.parametrize("width", [320, 390])
def test_no_tab_scrolls_sideways_on_a_phone(gateway, new_page, tmp_path, width):
    server = gateway(robot_photos=tmp_path / "robot-photos")
    page = new_page(width=width, height=800)
    page.goto(server.url)
    widths = {"login": page.evaluate("document.documentElement.scrollWidth")}
    sign_in(page, server.url)
    for tab in ("mission", "navigator", "reports", "photos"):
        page.click(f"#tab-link-{tab}")
        page.wait_for_selector(f"#tab-{tab}:not([hidden])")
        widths[tab] = page.evaluate("document.documentElement.scrollWidth")
    assert {name: value for name, value in widths.items() if value > width} == {}
