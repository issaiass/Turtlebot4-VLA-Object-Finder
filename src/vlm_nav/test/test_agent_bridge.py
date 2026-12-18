"""Agent bridge (epic 2.3): the gateway's client and the bridge talk over real HTTP with a fake robot."""

import json
import threading
import urllib.error
import urllib.request

import pytest
from werkzeug.serving import make_server

from vlm_nav.agent_bridge import create_bridge
from vlm_nav.agent_client import AgentBridgeError, RemoteAgentExecutor

TOKEN = "test-token-0123456789"


class FakeRobot:
    def __init__(self):
        self.stopped = False
        self.moves = []

    def decide(self, prompt):
        return '{"action": "look", "args": {}}'

    def look(self, label, attributes):
        return [{"label": label, "x": 4.0, "y": 1.0, "attributes": attributes, "photo": "p.png"}]

    def scan(self, queries):
        return {query: self.look(query[0], list(query[1])) for query in queries}

    def navigate(self, target):
        self.moves.append(target)
        return not self.stopped

    def rotate(self, degrees):
        return True

    def search_step(self, strategy, visited):
        return (9.0, 3.0) if (9.0, 3.0) not in visited else None

    @property
    def pose(self):
        return (-3.0, -1.0)

    def heading_deg(self):
        return 12.5

    def zone(self, name):
        return (1.0, 0.0)

    def request_stop(self):
        self.stopped = True

    def clear_stop(self):
        self.stopped = False

    def stop_requested(self):
        return self.stopped


@pytest.fixture()
def bridge():
    robot = FakeRobot()
    app = create_bridge(robot, TOKEN, zones={"home dock": (-3.0, -1.0)})
    server = make_server(host="127.0.0.1", port=0, app=app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}"
    yield robot, RemoteAgentExecutor(url, TOKEN, timeout=10)
    server.shutdown()


def test_client_calls_reach_the_robot_and_return_agent_shapes(bridge):
    robot, client = bridge
    assert client.decide("pick")  # model answer passes through as text
    assert client.look("red chair", ["red"])[0]["label"] == "red chair"
    scanned = client.scan([("red chair", ("red",)), ("blue barrel", ())])
    assert scanned[("red chair", ("red",))][0]["x"] == 4.0  # keys match what AgentLoop reads
    assert client.navigate((2.0, 3.0)) is True
    assert robot.moves == [(2.0, 3.0)]
    assert client.search_step("greedy", [(0.0, 0.0)]) == (9.0, 3.0)
    assert client.search_step("greedy", [(9.0, 3.0)]) is None
    assert client.pose == (-3.0, -1.0)
    assert client.zone("home dock") == (-3.0, -1.0)  # the bridge's zone table, not the robot's
    assert client.zone("nowhere") is None
    assert client.world.zones == {"home dock": (-3.0, -1.0)}


def test_pose_reply_carries_the_heading_when_the_robot_has_one(bridge):
    _robot, client = bridge
    request = urllib.request.Request(client.base_url + "/pose", headers={"X-Agent-Token": TOKEN})
    with urllib.request.urlopen(request, timeout=10) as response:
        assert json.loads(response.read()) == {"x": -3.0, "y": -1.0, "yaw_deg": 12.5}


def test_stop_reaches_the_robot_and_is_visible_to_the_loop(bridge):
    robot, client = bridge
    assert client.stop_requested() is False
    client.request_stop()
    assert robot.stopped and client.stop_requested() is True
    assert client.navigate((2.0, 3.0)) is False  # a stopped robot does not accept the goal
    client.clear_stop()
    assert client.stop_requested() is False


def test_calls_without_the_token_are_refused(bridge):
    _, client = bridge
    wrong = RemoteAgentExecutor(client.base_url, "wrong-token", timeout=10)
    with pytest.raises(AgentBridgeError):
        wrong.decide("pick")


def test_health_needs_no_token_and_bad_json_is_a_bad_request(bridge):
    _, client = bridge
    with urllib.request.urlopen(client.base_url + "/health", timeout=10) as response:
        assert response.status == 200
    request = urllib.request.Request(
        client.base_url + "/navigate",
        data=b"[1, 2]",
        method="POST",
        headers={"Content-Type": "application/json", "X-Agent-Token": TOKEN},
    )
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=10)
    assert error.value.code == 400


def test_unreachable_bridge_raises_an_os_error_for_the_loop():
    client = RemoteAgentExecutor("http://127.0.0.1:9", TOKEN, timeout=2)
    with pytest.raises(OSError):
        client.pose


def test_bridge_refuses_to_start_without_a_token():
    with pytest.raises(ValueError):
        create_bridge(FakeRobot(), "")


def test_an_agent_error_pauses_the_mission_and_is_logged(tmp_path):
    from vlm_nav.mission_service import MissionService, MockExecutor
    from vlm_nav.mission import State

    class NoWorld:  # an executor without a zone table: the agent cannot start
        pass

    service = MissionService(tmp_path, MockExecutor(["home dock"]))
    service.executor.plan = lambda prompt: '{"targets":[{"label":"red chair"}],"end_actions":[]}'
    mission = service.create("find the red chair")
    service.plan_agent(mission.id, ["home dock"])
    service.approve(mission.id)
    assert service.run_agent(mission.id, NoWorld()) is None
    assert mission.state is State.PAUSED
    texts = [e.payload.get("text", "") for e in mission.log.since() if e.type == "agent.decision"]
    assert any("Agent stopped with an error" in t for t in texts)


def test_robot_errors_are_500_with_the_cause_and_bad_requests_stay_400():
    from vlm_nav.perception import PerceptionError

    class BrokenRobot(FakeRobot):
        def scan(self, queries):
            raise PerceptionError("Insufficient valid depth at the detected object.")

    app = create_bridge(BrokenRobot(), TOKEN)
    client = app.test_client()
    ok = client.post("/scan", json={"queries": []}, headers={"X-Agent-Token": TOKEN})
    assert ok.status_code == 500 and "Insufficient valid depth" in ok.get_json()["error"]
    bad = client.post("/scan", data=b"[1]", content_type="application/json", headers={"X-Agent-Token": TOKEN})
    assert bad.status_code == 400


def test_bridge_error_text_reaches_the_agent_log():
    from vlm_nav.perception import PerceptionError

    class BrokenRobot(FakeRobot):
        def scan(self, queries):
            raise PerceptionError("Insufficient valid depth at the detected object.")

    app = create_bridge(BrokenRobot(), TOKEN)
    server = make_server(host="127.0.0.1", port=0, app=app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        client = RemoteAgentExecutor(f"http://127.0.0.1:{server.server_port}", TOKEN, timeout=10)
        with pytest.raises(AgentBridgeError) as error:
            client.scan([("red chair", ())])
        assert "Insufficient valid depth" in str(error.value)
    finally:
        server.shutdown()


def test_why_a_drive_did_not_arrive_reaches_the_client(bridge):
    robot, client = bridge
    robot.last_navigate_note = "the lidar does not match the map at the robot's position"
    robot.stopped = True  # this robot refuses the goal
    assert client.navigate((2.0, 3.0)) is False
    assert client.last_navigate_note == "the lidar does not match the map at the robot's position"


def test_a_robot_without_a_reason_gives_the_client_an_empty_one(bridge):
    _robot, client = bridge
    assert client.navigate((2.0, 3.0)) is True
    assert client.last_navigate_note == ""
