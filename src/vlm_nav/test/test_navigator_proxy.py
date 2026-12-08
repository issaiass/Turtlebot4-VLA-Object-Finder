"""24-N.1: the navigator through the gateway, behind the PIN session, with the instruction route guarded."""

import http.server
import json
import threading
from types import SimpleNamespace

import pytest
from flask import Flask

from vlm_nav import navigator_proxy
from vlm_nav.auth import hash_pin
from vlm_nav.gateway import create_app
from vlm_nav.mission import State
from vlm_nav.mission_service import MissionService, MockExecutor
from vlm_nav.settings import Settings

PIN = "482913"
WEB = __import__("pathlib").Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"


class FakeNavigator(http.server.BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *args):
        pass

    def answer(self, status, body, kind="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        FakeNavigator.seen.append(("GET", self.path))
        if self.path == "/status":
            self.answer(status=200, body=b'{"ready": true}')
        elif self.path == "/detection/3.jpg":
            self.answer(status=200, body=b"jpegbytes", kind="image/jpeg")
        elif self.path == "/depth.jpg":
            self.answer(status=200, body=b"depthjpeg", kind="image/jpeg")
        elif self.path == "/map.png":
            self.answer(status=200, body=b"mappng", kind="image/png")
        elif self.path == "/costmap/global.png":
            self.answer(status=200, body=b"costpng", kind="image/png")
        elif self.path == "/detection/4.jpg":
            self.answer(status=404, body=b'{"error": "That frame is no longer kept."}')
        elif self.path == "/video_feed":
            frame = b"--frame\r\nContent-Type: image/jpeg\r\n\r\n%s\r\n"
            self.answer(status=200, body=frame % b"AAAA" + frame % b"BBBB",
                        kind="multipart/x-mixed-replace; boundary=frame")
        else:
            self.answer(status=404, body=b"{}")

    def do_POST(self):
        size = int(self.headers["Content-Length"])
        body = self.rfile.read(size)
        FakeNavigator.seen.append(("POST", self.path, body))
        if self.path == "/infer":
            self.answer(status=200, body=b'{"type":"heartbeat"}\n{"type":"done"}\n', kind="application/x-ndjson")
        elif self.path == "/cancel":
            self.answer(status=200, body=b'{"cancellation_requested": true}')
        else:
            self.answer(status=404, body=b"{}")


@pytest.fixture
def navigator():
    FakeNavigator.seen = []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeNavigator)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


class FakeService:
    def __init__(self, state=None, position=None):
        self.active = "m1" if state else None
        self._state = state
        self.position = position

    def get(self, mission_id):
        return SimpleNamespace(state=self._state)

    def start_position(self):
        return self.position


def bare_client(url, service, limit=None):
    app = Flask(__name__)
    from vlm_nav.reasons import RejectedInput

    @app.errorhandler(RejectedInput)
    def refused(exc):
        return {"error": exc.to_dict()}, (429 if exc.code == "PIN_RATE_LIMITED" else 409)

    navigator_proxy.register(app, require_session=lambda handler: handler, service=service, url=url, limit=limit)
    return app.test_client()


def test_reading_routes_pass_the_navigator_answer_on(navigator):
    client = bare_client(navigator, FakeService())
    assert client.get("/api/navigator/status").get_json() == {"ready": True}
    image = client.get("/api/navigator/detection/3.jpg")
    assert image.data == b"jpegbytes" and image.mimetype == "image/jpeg"
    assert client.get("/api/navigator/detection/4.jpg").status_code == 404
    assert client.get("/api/navigator/depth.jpg").data == b"depthjpeg"


def test_the_map_and_the_costmap_are_passed_on_and_other_costmaps_are_refused(navigator):
    client = bare_client(navigator, FakeService())
    assert client.get("/api/navigator/map.png").data == b"mappng"
    assert client.get("/api/navigator/costmap/global.png").data == b"costpng"
    assert client.get("/api/navigator/costmap/../status.png").status_code == 404
    assert client.get("/api/navigator/costmap/secret.png").status_code == 400


def test_the_camera_stream_is_passed_on(navigator):
    reply = bare_client(navigator, FakeService()).get("/api/navigator/video_feed")
    assert reply.mimetype == "multipart/x-mixed-replace" and b"AAAA" in reply.data and b"BBBB" in reply.data


def test_an_instruction_is_passed_on_and_its_answer_streamed_back(navigator):
    client = bare_client(navigator, FakeService())
    reply = client.post("/api/navigator/infer", json={"prompt": "go to the standing person"})
    assert [json.loads(line)["type"] for line in reply.data.splitlines()] == ["heartbeat", "done"]
    sent = [item for item in FakeNavigator.seen if item[:2] == ("POST", "/infer")]
    assert json.loads(sent[0][2]) == {"prompt": "go to the standing person"}


@pytest.mark.parametrize("state", [State.RUNNING, State.PAUSED])
def test_an_instruction_is_refused_while_a_mission_runs_or_is_paused(navigator, state):
    reply = bare_client(navigator, FakeService(state=state)).post("/api/navigator/infer", json={"prompt": "go"})
    assert reply.status_code == 409 and reply.get_json()["error"]["code"] == "MISSION_STATE_INVALID"
    assert not [item for item in FakeNavigator.seen if item[:2] == ("POST", "/infer")]


def test_an_instruction_is_refused_while_the_start_position_is_not_trusted(navigator):
    service = FakeService(position={"trusted": False, "reason": "the robot moved before the check"})
    reply = bare_client(navigator, service).post("/api/navigator/infer", json={"prompt": "go"})
    assert reply.status_code == 409 and reply.get_json()["error"]["code"] == "POSITION_UNCONFIRMED"
    assert not FakeNavigator.seen


def test_too_many_instructions_in_a_minute_are_refused_but_cancel_is_not(navigator):
    clock = [0.0]
    limit = navigator_proxy.InstructionLimit(limit=2, window=60.0, clock=lambda: clock[0])
    client = bare_client(navigator, FakeService(), limit=limit)
    assert [client.post("/api/navigator/infer", json={"prompt": "go"}).status_code for _ in range(3)] == [200, 200, 429]
    assert client.post("/api/navigator/cancel").get_json() == {"cancellation_requested": True}
    clock[0] = 61.0
    assert client.post("/api/navigator/infer", json={"prompt": "go"}).status_code == 200


def test_an_unreachable_navigator_is_reported_not_hidden():
    client = bare_client("http://127.0.0.1:9", FakeService())  # nothing listens on port 9
    for reply in (client.get("/api/navigator/status"), client.post("/api/navigator/cancel"),
                  client.get("/api/navigator/video_feed"), client.post("/api/navigator/infer", json={"prompt": "go"})):
        assert reply.status_code == 502 and reply.get_json()["error"]["code"] == "NAVIGATOR_UNREACHABLE"


def test_the_gateway_routes_need_the_pin_session_and_exist_only_with_a_navigator(tmp_path, navigator):
    def gateway(url):
        service = MissionService(tmp_path, MockExecutor(["dock"], scene={}, photo_dir=tmp_path / "photos"))
        app = create_app(service, Settings(tmp_path / "settings.json"), hash_pin(PIN), [("dock", (0.0, 0.0, 0.0))],
                         report_dir=tmp_path / "reports", web_root=WEB, enforce_lan=True, background=False,
                         navigator_url=url)
        client = app.test_client()
        client.environ_base["REMOTE_ADDR"] = "192.168.1.20"
        return client

    client = gateway(navigator)
    for method, path in (("get", "/api/navigator/status"), ("get", "/api/navigator/video_feed"),
                         ("get", "/api/navigator/map.png"), ("get", "/api/navigator/costmap/global.png"),
                         ("post", "/api/navigator/infer"), ("post", "/api/navigator/cancel")):
        assert getattr(client, method)(path).status_code == 401, path
    assert not FakeNavigator.seen
    client.post("/api/login", json={"pin": PIN})
    assert client.get("/api/navigator/status").get_json() == {"ready": True}
    assert gateway(None).get("/api/navigator/status").status_code == 404
