"""With per-action approval, a drive the robot adds to a look waits for the operator (plan task 28-G.5)."""

import ast
import threading
import time
from pathlib import Path

import pytest
from werkzeug.serving import make_server

from test_action_approval import wait_until
from test_agent_bridge import TOKEN, FakeRobot
from vlm_nav.action_approval import APPROVED, DENIED, STOPPED, ApprovalGate
from vlm_nav.agent_bridge import create_bridge
from vlm_nav.agent_client import AgentBridgeError, RemoteAgentExecutor
from vlm_nav.agent_loop import AgentLoop
from vlm_nav.reasons import RejectedInput
from vlm_nav.view_drive import ViewDrivePermit

SPOT = (1.5, 0.0)


class ViewingRobot(FakeRobot):
    """A robot whose look wants one drive for a better view, as the real one can."""

    def __init__(self):
        super().__init__()
        self.permit = ViewDrivePermit(seconds=5.0)
        self.limits = []
        self.world = type("World", (), {"zones": {}})()

    def require_view_approval(self, required):
        self.permit.require(required)

    def pending_view_drive(self):
        return self.permit.pending()

    def answer_view_drive(self, request_id, allowed):
        self.permit.answer(request_id, allowed)

    def request_stop(self):
        super().request_stop()
        self.permit.cancel()

    def clear_stop(self):
        super().clear_stop()
        self.permit.require(False)

    def look(self, label, attributes):
        self.permit.drive(
            "better view: drive to (1.5, 0.0)",
            stopped=lambda: self.stopped,
            stop=self.request_stop,
            navigate=lambda: self.navigate(SPOT),
        )
        return []

    def scan(self, queries):
        return {query: self.look(query[0], list(query[1])) for query in queries}

    def start_search(self, seconds):
        self.limits.append("start")

    def end_search(self):
        self.limits.append("end")
        return False


@pytest.fixture()
def served():
    robot = ViewingRobot()
    app = create_bridge(robot, TOKEN)
    server = make_server(host="127.0.0.1", port=0, app=app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield robot, RemoteAgentExecutor(f"http://127.0.0.1:{server.server_port}", TOKEN, timeout=10)
    server.shutdown()


def look(client):
    return client.scan([("red chair", ())])


def test_without_approval_the_robot_drives_on_its_own(served):
    robot, client = served
    look(client)
    assert robot.moves == [SPOT]


def test_the_drive_waits_and_starts_only_after_the_answer(served):
    robot, client = served
    seen = []

    def allow(text):
        time.sleep(0.2)
        seen.append((text, list(robot.moves)))
        return True

    client.set_view_drive_handler(allow)
    look(client)
    assert seen == [("better view: drive to (1.5, 0.0)", [])] and robot.moves == [SPOT]


def test_a_skipped_drive_lets_the_look_go_on(served):
    robot, client = served
    client.set_view_drive_handler(lambda text: False)
    look(client)
    assert robot.moves == [] and not robot.stopped


def test_a_refusal_that_ends_the_run_stops_the_robot_without_driving(served):
    robot, client = served

    def refuse(text):
        raise KeyError("denied")

    client.set_view_drive_handler(refuse)
    with pytest.raises(KeyError):
        look(client)
    assert robot.moves == [] and robot.stopped


def test_stop_releases_a_waiting_drive(served):
    robot, client = served
    thread = threading.Thread(target=lambda: robot.look("red chair", []), daemon=True)
    robot.permit.require(True)
    thread.start()
    wait_until(lambda: robot.permit.pending() is not None)
    request = robot.permit.pending().id
    client.request_stop()
    thread.join(5.0)
    assert not thread.is_alive() and robot.moves == []
    with pytest.raises(RejectedInput):
        robot.permit.answer(request, allowed=True)


def test_a_drive_nobody_answers_is_not_made_and_ends_the_look():
    permit = ViewDrivePermit(seconds=0.05)
    permit.require(True)
    calls = []
    made = permit.drive(
        "drive", stopped=lambda: False, stop=lambda: calls.append("stop"), navigate=lambda: calls.append("drive")
    )
    assert made is False and calls == ["stop"]


def test_an_answer_for_no_waiting_drive_is_refused(served):
    _robot, client = served
    client.set_view_drive_handler(lambda text: True)
    with pytest.raises(AgentBridgeError, match="409"):
        client._call("POST", "/view_approval/answer", {"id": "nothing", "allow": True})


def test_a_robot_that_cannot_ask_refuses_a_run_that_needs_approval():
    app = create_bridge(FakeRobot(), TOKEN)
    answer = app.test_client().post("/view_approval", json={"required": True}, headers={"X-Agent-Token": TOKEN})
    assert answer.status_code == 500


def run_loop(client, replies):
    texts = []

    def approve(text, opened):
        texts.append(text)
        return replies.pop(0)

    report = AgentLoop(client, ["red chair"], max_steps=0, clock=time.monotonic, approve=approve).run("find it")
    return texts, report


@pytest.fixture()
def looping(served):
    robot, client = served
    client._world = robot.world
    client.envelope = lambda: None
    return robot, client


def test_the_loop_asks_for_the_look_and_then_for_its_drive(looping):
    robot, client = looping
    texts, _report = run_loop(client, replies=[APPROVED, APPROVED])
    assert texts[0].startswith("look") and texts[1].startswith("better view")
    assert robot.moves == [SPOT] and not robot.permit.required
    assert robot.limits[:4] == ["start", "end", "start", "end"]  # the search limit was held while waiting


@pytest.mark.parametrize("reply, status", [(DENIED, "not_approved"), (STOPPED, "stopped")])
def test_a_denied_or_stopped_drive_inside_a_look_ends_the_run(looping, reply, status):
    robot, client = looping
    _texts, report = run_loop(client, replies=[APPROVED, reply])
    assert report.status == status and robot.moves == [] and robot.stopped


def test_approve_all_covers_the_drives_inside_a_look(looping):
    robot, client = looping
    gate = ApprovalGate()
    answered = threading.Thread(
        target=lambda: (wait_until(lambda: gate.pending is not None), gate.answer(gate.pending.id, "approve_all")),
        daemon=True,
    )
    answered.start()
    AgentLoop(
        client, ["red chair"], max_steps=0, clock=time.monotonic,
        approve=lambda text, opened: gate.ask(text, opened=opened, poll=0.01),
    ).run("find it")
    assert robot.moves == [SPOT]


def test_every_drive_inside_a_look_goes_through_the_permit():
    """RobotExecutor needs ROS, so its source is checked: no look or scan method drives without asking."""
    source = (Path(__file__).resolve().parents[1] / "vlm_nav" / "robot_agent.py").read_text(encoding="utf-8")
    executor = next(n for n in ast.parse(source).body if isinstance(n, ast.ClassDef) and n.name == "RobotExecutor")
    looking = {"look", "scan", "_better_look", "_look_deeper", "_step_back_look", "_side_look"}
    methods = {n.name: n for n in executor.body if isinstance(n, ast.FunctionDef)}
    assert looking <= set(methods)
    driving = {"navigate", "_navigate_once", "back_out"}
    direct = [
        (name, node.func.attr)
        for name in looking
        for node in ast.walk(methods[name])
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in driving
    ]
    assert direct == []
