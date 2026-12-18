"""Helpers of the browser tests (plan epic 39): a gateway on a free port, mock robots, and the sign-in step."""
import glob
import os
import pathlib
import sys
import threading
import time

import pytest

from werkzeug.serving import make_server

from vlm_nav.auth import hash_pin  # noqa: E402
from vlm_nav.gateway import create_app  # noqa: E402
from vlm_nav.manual_drive import ManualDrive  # noqa: E402
from vlm_nav.mission_service import MissionService, MockExecutor  # noqa: E402
from vlm_nav.mock_world import MockWorld, WorldExecutor, WorldObject  # noqa: E402
from vlm_nav.settings import Settings  # noqa: E402

sys.path[:0] = [str(pathlib.Path(__file__).resolve().parents[1])]  # the unit tests' helpers
from test_agent_service import GRID, GoalPlanner, find_model  # noqa: E402
from test_agent_service import ZONES as AGENT_ZONES  # noqa: E402

REPO = pathlib.Path(__file__).resolve().parents[4]
WEB = REPO / "src" / "vlm_nav_web" / "web"
FAILURES = REPO / "artifacts" / "e2e"
PIN = "482913"
REVIEWER_PIN = "135790"
ZONES = [("aisle A", (1.0, 0.0, 0.0)), ("dock", (-3.0, -1.0, 0.0))]
PAGE_TIMEOUT_MS = 15000


def _chromium(playwright):
    """The browser binary: CHROMIUM, else the one Playwright installed. Skips without one, fails when required."""
    path = os.environ.get("CHROMIUM") or playwright.chromium.executable_path
    if not os.path.exists(path):
        found = sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome")))
        path = found[-1] if found else ""
    if not path:
        message = "no Chromium binary (set CHROMIUM, or run: python -m playwright install chromium)"
        if os.environ.get("E2E_REQUIRED"):
            pytest.fail(message)
        pytest.skip(message)
    return path



class SlowExecutor(MockExecutor):
    """A mock robot that takes its time to arrive, so a mission is still running when the test presses STOP."""

    def __init__(self, *args, drive_s=20.0, **kwargs):
        super().__init__(*args, **kwargs)
        self.drive_s = drive_s
        self.driving = threading.Event()  # set while a drive is under way
        self.driven = []  # ids of the stops a drive was started for

    def navigate(self, stop):
        self.cancelled = False
        self.driven.append(stop.id)
        self.driving.set()
        start = time.monotonic()
        while time.monotonic() < start + self.drive_s and not self.cancelled:  # drive_s may be shortened meanwhile
            time.sleep(0.02)
        self.driving.clear()
        return not self.cancelled


class AgentRobot(WorldExecutor):
    """The mock agent robot with manual drive: it keeps every heartbeat the page sends, with the time it arrived."""

    def __init__(self, drive_s=0.0):
        world = MockWorld(
            zones=AGENT_ZONES, viewpoints=GRID, objects=[WorldObject("red chair", x=3.0, y=0.0)], home=(0.0, 0.0))
        super().__init__(world, (0.0, 0.0), find_model)
        self.manual = ManualDrive(heartbeat_s=0.5)
        self.heartbeats = []  # (time, linear, angular)

    def manual_start(self):
        self.manual.start()
        return self.manual.state()

    def manual_drive(self, linear, angular):
        self.heartbeats.append((time.monotonic(), linear, angular))
        self.manual.beat(linear=linear, angular=angular)

    def manual_end(self, reason="operator"):
        return self.manual.end(reason)

    def manual_state(self):
        return self.manual.state()

    def beats_since(self, moment):
        """The heartbeats that arrived after a moment (time.monotonic())."""
        return [beat for beat in self.heartbeats if beat[0] > moment]


class Gateway:
    """A gateway on a free local port, with its mission service and mock executor, for one test."""

    def __init__(self, tmp_path, **options):
        supplied = options.pop("executor") if "executor" in options else None
        agent = options.get("agent_executor")
        if supplied is None and agent is not None:
            supplied = GoalPlanner(list(AGENT_ZONES))  # reads "find the red chair" into a goal
        self.executor = supplied or MockExecutor(
            [name for name, _ in ZONES], scene={}, photo_dir=tmp_path / "photos")
        self.service = MissionService(tmp_path, self.executor)
        options = {"reviewer_pin_hash": hash_pin(REVIEWER_PIN), "background": True, **options}
        self.app = create_app(
            self.service, Settings(tmp_path / "settings.json"), hash_pin(PIN),
            list(AGENT_ZONES.items()) if agent is not None else ZONES, report_dir=tmp_path / "reports",
            web_root=WEB, enforce_lan=False, **options)
        self.server = make_server(host="127.0.0.1", port=0, app=self.app, threaded=True)
        self.url = f"http://127.0.0.1:{self.server.server_port}/"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def forget_sessions(self):
        """Make the server forget every login, as when a session has expired."""
        sessions = self.app.config["sessions"]
        sessions._tokens.clear()

    def stop(self):
        self.forget_sessions()  # a process that stops drops its open streams; the lingering threads of this one end
        deadline = time.monotonic() + 5
        while self.app.config["stream_slots"].open and time.monotonic() < deadline:
            time.sleep(0.05)
        self.server.shutdown()
        self.thread.join(5)


def sign_in(page, url, pin=PIN):
    """Open the page and sign in with a PIN; returns once the signed-in view shows."""
    page.goto(url)
    page.fill("#pin", pin)
    page.click("#login-form button")
    page.wait_for_selector("#app:not([hidden])")
