"""The Navigator tab: the dashboard that used to be the page on port 8000, against a stand-in navigator."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from e2e_support import sign_in

TELEMETRY = {
    "pose": {"x": 1.25, "y": -2.5, "yaw": 1.5708}, "speed": {"linear": 0.0, "angular": 0.0}, "variance": 0.012,
    "battery": {"percent": 81, "voltage": 15.2}, "map": None, "costmaps": {}, "trail": [], "plan": [], "particles": [],
    "scan": [], "footprint": [], "target": None, "objects": [], "detections": [],
}
STATUS = {"ready": True, "busy": False, "stationary": True, "reasons": [], "target": None, "checks": {
    name: True for name in ["camera", "calibration", "model", "nav2", "tf", "odometry", "start_position", "clock"]}}


class Navigator(BaseHTTPRequestHandler):
    """Answers like web_bridge. An instruction is streamed one event at a time, when the test lets it."""

    events = []
    release = threading.Semaphore(value=0)

    def _json(self, data):
        body = json.dumps(data).encode()
        self.send_response(code=200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        answers = {"/telemetry": TELEMETRY, "/status": STATUS}
        if self.path in answers:
            self._json(answers[self.path])
        else:
            self.send_error(code=404)

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(code=200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()
        for event in self.events:
            if not self.release.acquire(timeout=20):
                return
            self.wfile.write((json.dumps(event) + "\n").encode())
            self.wfile.flush()

    def log_message(self, *args):
        pass


@pytest.fixture
def navigator_page(gateway, new_page):
    """Open the Navigator tab on a gateway that talks to the stand-in: open(width) -> page."""
    Navigator.events, Navigator.release = [], threading.Semaphore(value=0)
    server = ThreadingHTTPServer(server_address=("127.0.0.1", 0), RequestHandlerClass=Navigator)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = gateway(navigator_url=f"http://127.0.0.1:{server.server_port}").url

    def open_tab(width=1400):
        page = new_page(width=width, height=1000)
        sign_in(page, url)
        page.click("#tab-link-navigator")
        page.wait_for_selector("#tab-navigator:not([hidden])")
        return page

    yield open_tab
    server.shutdown()
    server.server_close()


def says(page, selector, words):
    page.locator(selector, has_text=words).first.wait_for()


def test_the_tiles_and_chips_show_the_robot_telemetry(navigator_page):
    page = navigator_page()
    says(page, "#nav-k-pos", "1.25, -2.50")
    says(page, "#nav-k-yaw", "90°")
    says(page, "#nav-k-batt", "81%")
    says(page, "#nav-chip-loc", "Localization: good")
    says(page, "#nav-chip-motion", "Motion: stopped")
    says(page, "#nav-chip-system", "System: ready")


def test_the_readiness_row_has_the_checks_of_both_old_pages(navigator_page):
    page = navigator_page()
    page.wait_for_function("document.querySelectorAll('#nav-checks li.ok').length === 11")
    names = page.locator("#nav-checks li span").all_inner_texts()
    assert {"Stationary", "Pose", "Service", "Depth calibration"} <= set(names)


def test_the_nav2_view_has_its_layers_and_view_buttons(navigator_page):
    page = navigator_page()
    assert page.locator("#nav-map-card input[data-layer]").count() == 9
    page.click("button[data-view=fit]")
    assert page.get_attribute("button[data-view=fit]", "aria-pressed") == "true"
    assert page.get_attribute("button[data-view=follow]", "aria-pressed") == "false"


def test_an_instruction_moves_the_steps_shows_the_timer_and_draws_the_box(navigator_page):
    page = navigator_page()
    Navigator.events = [
        {"type": "feedback", "status": "thinking"},
        {"type": "feedback", "status": "validating", "text": json.dumps({"bbox": [100, 200, 500, 700]})},
        {"type": "done", "success": True, "message": "arrived"},
    ]
    page.fill("#nav-prompt", "go to the red chair")
    page.click("#nav-send")
    Navigator.release.release()
    says(page, "#nav-progress", "Thinking")
    says(page, ".nd-steps li.active", "Think")
    says(page, "#nav-timing", "elapsed")
    says(page, "#nav-chip-mission", "Instruction: running")
    time.sleep(0.3)
    Navigator.release.release()
    page.wait_for_function("document.getElementById('nav-box').getAttribute('visibility') === 'visible'")
    assert page.get_attribute("#nav-box", "width") == "400"
    Navigator.release.release()
    says(page, "#nav-progress", "Navigation complete")
    says(page, ".nd-steps li.active", "Done")
    says(page, "#nav-timing", "Model time")
    says(page, "#nav-chip-mission", "Instruction: idle")


def test_detections_can_be_hidden(navigator_page):
    page = navigator_page()
    page.uncheck("#nav-show-marks")
    assert page.is_hidden("#nav-marks")
    page.check("#nav-show-marks")
    assert page.is_visible("#nav-marks")


def test_the_tab_is_full_width_and_the_other_tabs_are_not(navigator_page):
    page = navigator_page()
    width = "document.querySelector('main').getBoundingClientRect().width"
    page.wait_for_function(width + " > 1350")
    page.click("#tab-link-mission")
    page.wait_for_function(width + " <= 860")


def test_telemetry_is_not_polled_while_the_tab_is_closed(navigator_page):
    page = navigator_page()
    says(page, "#nav-k-pos", "1.25")
    page.click("#tab-link-reports")  # not Mission: the small map there reads the telemetry too
    page.wait_for_timeout(800)
    asked = []
    page.on("request", lambda request: asked.append(request.url) if "/api/navigator/telemetry" in request.url else None)
    page.wait_for_timeout(1500)
    assert asked == []
