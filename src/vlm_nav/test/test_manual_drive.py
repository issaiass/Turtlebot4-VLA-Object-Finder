"""Plan 32-D: manual takeover with a deadman. The logic, the bridge, and the gateway routes."""
import threading
from pathlib import Path

import pytest
from werkzeug.serving import make_server

from vlm_nav.agent_bridge import create_bridge
from vlm_nav.agent_client import AgentBridgeError, RemoteAgentExecutor
from vlm_nav.auth import hash_pin
from vlm_nav.gateway import create_app
from vlm_nav.manual_drive import ManualDrive
from vlm_nav.mission_service import MissionService, MockExecutor
from vlm_nav.settings import Settings

ZONES = [("aisle A", (1.0, 0.0, 0.0)), ("dock", (-3.0, -1.0, 0.0))]
WEB = Path(__file__).resolve().parents[2] / "vlm_nav_web" / "web"
OPERATOR_PIN, REVIEWER_PIN, TOKEN = "482913", "770011", "test-token-0123456789"
CLEAR = {"front_min": 3.0, "rear_min": 3.0}


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


@pytest.fixture
def drive():
    clock = Clock()
    drive = ManualDrive(clock=clock)
    drive.clock_for_test = clock
    return drive


def test_nothing_is_published_before_the_takeover(drive):
    assert drive.command(**CLEAR) == (0.0, 0.0)
    with pytest.raises(PermissionError):
        drive.beat(linear=1.0, angular=0.0)


def test_a_heartbeat_gives_the_capped_velocity(drive):
    drive.start()
    drive.beat(linear=1.0, angular=-1.0)
    assert drive.command(**CLEAR) == (0.15, -0.5)
    drive.beat(linear=0.5, angular=0.0)
    assert drive.command(**CLEAR) == (0.075, 0.0)


def test_without_a_fresh_heartbeat_the_velocity_is_zero(drive):
    drive.start()
    drive.beat(linear=1.0, angular=1.0)
    drive.clock_for_test.now += 0.4
    assert drive.command(**CLEAR) != (0.0, 0.0)
    drive.clock_for_test.now += 0.2  # 0.6 s since the last heartbeat
    assert drive.command(**CLEAR) == (0.0, 0.0)
    drive.beat(linear=1.0, angular=1.0)  # a new heartbeat drives again
    assert drive.command(**CLEAR) == (0.15, 0.5)


def test_the_takeover_ends_by_itself_after_the_idle_time(drive):
    drive.start()
    drive.beat(linear=1.0, angular=0.0)
    drive.clock_for_test.now += 121
    assert drive.command(**CLEAR) == (0.0, 0.0)
    assert drive.active is False and drive.state()["ended"] == "idle"


def test_forward_is_blocked_near_an_obstacle_and_when_the_lidar_is_unknown(drive):
    drive.start()
    drive.beat(linear=1.0, angular=0.5)
    assert drive.command(front_min=0.3, rear_min=3.0) == (0.0, 0.25)  # turning is still allowed
    assert drive.command(front_min=None, rear_min=3.0)[0] == 0.0
    assert drive.command(front_min=0.0, rear_min=3.0)[0] == 0.0  # the robot's "blocked until a scan" value
    drive.beat(linear=-1.0, angular=0.0)
    assert drive.command(front_min=3.0, rear_min=0.2)[0] == 0.0
    assert drive.command(front_min=0.1, rear_min=3.0)[0] == -0.15  # an obstacle in front does not stop reversing


@pytest.mark.parametrize("linear,angular", [(2, 0), (0, -1.5), (float("nan"), 0), (None, 0), (True, 0), ("1", 0)])
def test_a_heartbeat_outside_minus_one_to_one_is_refused(drive, linear, angular):
    drive.start()
    with pytest.raises(ValueError):
        drive.beat(linear=linear, angular=angular)
    assert drive.command(**CLEAR) == (0.0, 0.0)


def test_end_returns_control_and_the_next_command_is_zero(drive):
    drive.start()
    drive.beat(linear=1.0, angular=0.0)
    assert drive.end("stop") is True
    assert drive.command(**CLEAR) == (0.0, 0.0) and drive.end("stop") is False
    assert drive.state()["ended"] == "stop"


# --- the bridge and the client over real HTTP -------------------------------------------------------------------


class FakeRobot:
    """A robot with a ManualDrive and a goal that can be running."""

    def __init__(self):
        self.manual = ManualDrive()
        self.moving = False
        self.stops = 0

    def manual_start(self):
        if self.moving:
            raise RuntimeError("The robot is still moving; stop it first.")
        self.manual.start()
        return self.manual.state()

    def manual_drive(self, linear, angular):
        self.manual.beat(linear=linear, angular=angular)

    def manual_end(self, reason="operator"):
        return self.manual.end(reason)

    def manual_state(self):
        return self.manual.state()

    def request_stop(self):
        self.stops += 1
        self.manual.end("stop")
        return False

    def stop_requested(self):
        return False

    def clear_stop(self):
        pass


@pytest.fixture
def bridge():
    robot = FakeRobot()
    server = make_server(host="127.0.0.1", port=0, app=create_bridge(robot, TOKEN), threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield robot, RemoteAgentExecutor(f"http://127.0.0.1:{server.server_port}", TOKEN)
    server.shutdown()


def test_the_client_takes_over_drives_and_gives_control_back(bridge):
    robot, client = bridge
    assert client.manual_start()["active"] is True
    client.manual_drive(linear=0.5, angular=0.0)
    assert robot.manual.command(**CLEAR) == (0.075, 0.0)
    assert client.manual_end() is True and robot.manual.active is False


def test_the_bridge_refuses_a_heartbeat_before_the_takeover_and_a_bad_one(bridge):
    robot, client = bridge
    with pytest.raises(AgentBridgeError, match="409"):
        client.manual_drive(linear=0.5, angular=0.0)
    client.manual_start()
    with pytest.raises(AgentBridgeError, match="400"):
        client.manual_drive(linear=5, angular=0)


def test_the_takeover_is_refused_while_the_robot_still_moves(bridge):
    robot, client = bridge
    robot.moving = True
    with pytest.raises(AgentBridgeError, match="409"):
        client.manual_start()


def test_stop_ends_the_takeover(bridge):
    robot, client = bridge
    client.manual_start()
    client.request_stop()
    assert robot.manual.active is False


# --- the gateway routes --------------------------------------------------------------------------------------------


class GatewayRobot(FakeRobot):
    def manual_start(self):
        if self.moving:  # what the bridge client raises when the robot answers 409
            raise AgentBridgeError("agent bridge refused /manual/start: HTTP 409 The robot is still moving.")
        return super().manual_start()


@pytest.fixture
def app(tmp_path):
    robot = GatewayRobot()
    service = MissionService(tmp_path, MockExecutor([z for z, _ in ZONES], scene={}, photo_dir=tmp_path / "photos"))
    app = create_app(
        service, Settings(tmp_path / "settings.json"), hash_pin(OPERATOR_PIN), ZONES, report_dir=tmp_path / "reports",
        web_root=WEB, enforce_lan=True, background=False, agent_executor=robot,
        reviewer_pin_hash=hash_pin(REVIEWER_PIN),
    )
    app.config["robot"], app.config["service"] = robot, service
    return app


def session(app, pin):
    client = app.test_client()
    client.environ_base["REMOTE_ADDR"] = "192.168.1.20"
    assert client.post("/api/login", json={"pin": pin}).status_code == 200
    return client


def test_the_operator_takes_over_drives_and_ends(app):
    operator, robot = session(app, OPERATOR_PIN), app.config["robot"]
    assert operator.post("/api/manual/start").get_json()["active"] is True
    assert operator.post("/api/manual/drive", json={"linear": 1, "angular": 0}).status_code == 200
    assert robot.manual.command(**CLEAR) == (0.15, 0.0)
    assert operator.get("/api/manual").get_json()["active"] is True
    assert operator.post("/api/manual/end").get_json() == {"ended": True, "was_active": True}
    assert robot.manual.active is False


def test_a_reviewer_cannot_take_over_or_drive_but_can_read_the_state(app):
    reviewer, robot = session(app, REVIEWER_PIN), app.config["robot"]
    for path in ("/api/manual/start", "/api/manual/drive", "/api/manual/end"):
        assert reviewer.post(path, json={"linear": 1, "angular": 0}).status_code == 403
    assert robot.manual.active is False and reviewer.get("/api/manual").status_code == 200


def test_taking_over_pauses_a_running_mission_and_stops_the_robot(app):
    operator, robot, service = session(app, OPERATOR_PIN), app.config["robot"], app.config["service"]
    mission_id = operator.post("/api/missions", json={"text": "check aisle A"}).get_json()["id"]
    operator.post(f"/api/missions/{mission_id}/plan")
    operator.post(f"/api/missions/{mission_id}/approve")
    assert operator.post("/api/manual/start").status_code == 200
    assert service.get(mission_id).state.value == "paused" and robot.stops >= 1


def test_taking_over_is_refused_while_the_agent_still_stops_or_the_robot_moves(app):
    operator, robot, service = session(app, OPERATOR_PIN), app.config["robot"], app.config["service"]
    service.executing.add("m1")
    assert operator.post("/api/manual/start").status_code == 409
    service.executing.clear()
    robot.moving = True
    assert operator.post("/api/manual/start").status_code == 409
    assert robot.manual.active is False


def test_a_bad_heartbeat_is_refused_by_the_gateway(app):
    operator = session(app, OPERATOR_PIN)
    operator.post("/api/manual/start")
    for body in ({"linear": 3, "angular": 0}, {"linear": "x", "angular": 0}, {}):
        assert operator.post("/api/manual/drive", json=body).status_code == 400


def test_the_takeover_is_audited_but_the_heartbeats_are_not(app, tmp_path):
    operator = session(app, OPERATOR_PIN)
    operator.post("/api/manual/start")
    for _ in range(5):
        operator.post("/api/manual/drive", json={"linear": 0.2, "angular": 0})
    operator.post("/api/manual/end")
    text = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert text.count("/api/manual/start") == 1 and text.count("/api/manual/end") == 1
    assert "/api/manual/drive" not in text
    kinds = [e["detail"].get("kind") for e in app.config["service"].journal.read("-")]
    assert kinds == ["manual_takeover_start", "manual_takeover_end"]


def test_without_a_robot_manual_drive_is_refused(tmp_path):
    service = MissionService(tmp_path, MockExecutor([z for z, _ in ZONES], scene={}, photo_dir=tmp_path / "photos"))
    app = create_app(service, Settings(tmp_path / "s.json"), hash_pin(OPERATOR_PIN), ZONES, web_root=WEB,
                     report_dir=tmp_path / "reports", enforce_lan=True, background=False)
    assert session(app, OPERATOR_PIN).post("/api/manual/start").status_code == 409
