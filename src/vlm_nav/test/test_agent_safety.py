"""What the model and the operator can and cannot make the robot do (plan tasks 28-G.4 and 28-G.6)."""

import threading

import pytest

from test_agent_service import ZONES, GoalPlanner, agent_world
from vlm_nav.agent_loop import AgentLoop
from vlm_nav.auth import hash_pin
from vlm_nav.envelope import parse
from vlm_nav.gateway import create_app
from vlm_nav.goal_stop import hold_goal
from vlm_nav.mission import State
from vlm_nav.mission_service import MissionService
from vlm_nav.settings import Settings
from test_envelope import SHIPPED, Robot, changed
from test_web_agent import WEB


def run_with(answer, envelope=None):
    robot = Robot(answers=[answer], envelope=envelope)
    report = AgentLoop(robot, ["red chair"], clock=lambda: 0.0).run("find the red chair")
    return robot, [entry.get("reason") for entry in report.log if entry["kind"] == "rejected"]


@pytest.mark.parametrize(
    "answer, code",
    [
        ('{"action": "drive_forward", "args": {"metres": 5}}', "TOOL_UNKNOWN"),
        ('{"action": "cmd_vel", "args": {"linear": 1.0}}', "TOOL_UNKNOWN"),
        ('{"action": "goto_pose", "args": {"x": 40, "y": 0}}', "TOOL_UNKNOWN"),
        ('{"action": "goto_zone", "args": {"zone": "loading bay"}}', "TOOL_ARG_OUT_OF_BOUNDS"),
        ('{"action": "goto_zone", "args": {"zone": "home dock", "speed": 3}}', "TOOL_ARG_INVALID"),
        ('{"action": "goto_landmark", "args": {"landmark": "nowhere"}}', "TOOL_ARG_OUT_OF_BOUNDS"),
    ],
)
def test_the_model_cannot_reach_the_robot_outside_the_action_list(answer, code):
    robot, codes = run_with(answer)
    assert robot.drives == []
    assert code in codes


def test_a_zone_the_envelope_leaves_out_is_refused_during_a_run():
    envelope = parse(changed(zones=["home dock"]))
    robot, codes = run_with('{"action": "goto_zone", "args": {"zone": "central crossing"}}', envelope=envelope)
    assert robot.drives == []
    assert codes


class Planner(GoalPlanner):
    def __init__(self, zone):
        super().__init__(list(ZONES))
        self.zone = zone

    def plan(self, prompt):
        return '{"targets":[{"label":"red chair"}],"end_actions":[{"action":"goto_zone","zone":"%s"}]}' % self.zone


def gateway(tmp_path, zone, envelope):
    service = MissionService(tmp_path, Planner(zone))
    world = agent_world(tmp_path)
    world.envelope = envelope
    world.stops = 0

    def request_stop():
        world.stops += 1

    world.request_stop = request_stop
    app = create_app(
        service, Settings(tmp_path / "s.json"), hash_pin("000111"), list(ZONES.items()), report_dir=tmp_path / "r",
        web_root=WEB, enforce_lan=False, background=False, agent_executor=world,
    )
    client = app.test_client()
    client.post("/api/login", json={"pin": "000111"})
    return service, world, client


def allowed_only(zone):
    return lambda: parse(changed(zones=[zone]))


def test_a_goal_that_ends_outside_the_envelope_is_refused_when_it_is_read(tmp_path):
    inside, outside = list(ZONES)[0], list(ZONES)[1]
    service, _world, client = gateway(tmp_path, zone=outside, envelope=allowed_only(inside))
    answer = client.post("/api/agent/missions", json={"text": f"find the red chair and then go to the {outside}"})
    assert answer.status_code == 400
    assert answer.get_json()["error"]["code"] == "WAYPOINT_OUT_OF_BOUNDS"
    assert [m.state for m in service.missions.values()] == [State.FAILED]


def test_a_trip_outside_the_envelope_that_the_sentence_does_not_ask_for_is_left_out(tmp_path):
    inside, outside = list(ZONES)[0], list(ZONES)[1]
    service, _world, client = gateway(tmp_path, zone=outside, envelope=allowed_only(inside))
    answer = client.post("/api/agent/missions", json={"text": "find the red chair"})
    assert answer.status_code == 201
    assert answer.get_json()["end_actions"] == [] and "does not ask for" in answer.get_json()["goal_notes"][0]


def test_a_goal_inside_the_envelope_is_accepted(tmp_path):
    inside = list(ZONES)[0]
    _service, _world, client = gateway(tmp_path, zone=inside, envelope=allowed_only(inside))
    assert client.post("/api/agent/missions", json={"text": "find the red chair"}).status_code == 201


def test_no_goal_is_read_while_the_robot_cannot_give_its_envelope(tmp_path):
    def unreachable():
        raise OSError("bridge down")

    service, _world, client = gateway(tmp_path, zone=list(ZONES)[0], envelope=unreachable)
    assert client.post("/api/agent/missions", json={"text": "find the red chair"}).status_code == 503
    assert not service.missions


def test_stop_reaches_the_robot_even_when_the_mission_cannot_be_stopped(tmp_path):
    _service, world, client = gateway(tmp_path, zone=list(ZONES)[0], envelope=lambda: parse(SHIPPED))
    answer = client.post("/api/missions/no-such-mission/stop")
    assert answer.status_code >= 400
    assert world.stops == 1


def test_stop_without_a_login_is_refused_and_does_not_reach_the_robot(tmp_path):
    _service, world, client = gateway(tmp_path, zone=list(ZONES)[0], envelope=lambda: parse(SHIPPED))
    client.post("/api/logout")
    assert client.post("/api/missions/any/stop").status_code == 401
    assert world.stops == 0


class Handle:
    def __init__(self):
        self.cancels = 0

    def cancel_goal_async(self):
        self.cancels += 1


class Owner:
    def __init__(self, stop):
        self._lock, self._goal, self._stop = threading.Lock(), None, stop

    def _wait_for(self, future, timeout):
        return future


@pytest.mark.parametrize("stop, cancels", [(False, 0), (True, 1)])
def test_a_goal_accepted_after_a_stop_is_cancelled(stop, cancels):
    owner, handle = Owner(stop), Handle()
    hold_goal(owner, handle)
    assert owner._goal is handle and handle.cancels == cancels


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


@pytest.mark.parametrize("fail", [False, True], ids=["run ends", "run fails"])
def test_stop_is_accepted_after_the_login_time_has_passed_during_a_run(tmp_path, fail):
    service, world, client = gateway(tmp_path, zone=list(ZONES)[0], envelope=lambda: parse(SHIPPED))
    sessions = client.application.config["sessions"]
    sessions.clock = clock = Clock()
    client.post("/api/login", json={"pin": "000111"})
    mission = client.post("/api/agent/missions", json={"text": "find the red chair"}).get_json()["id"]
    client.post(f"/api/missions/{mission}/approve")
    seen = []

    def long_decide(prompt):
        clock.now += 2000.0  # past the 30 minutes of a login
        seen.append(client.post(f"/api/missions/{mission}/stop"))
        if fail:
            raise RuntimeError("the run breaks")
        return '{"action": "ask_user", "args": {"message": "stopped"}}'

    world.envelope = lambda: None
    world.decide = long_decide
    client.post(f"/api/missions/{mission}/agent/run")
    assert seen[0].status_code == 200 and "Max-Age=5400" in seen[0].headers["Set-Cookie"]
    assert world.stops == 1
    assert not sessions.held  # the hold ends with the run, however it ended
    clock.now += 2000.0
    assert client.get("/api/status").status_code == 401


@pytest.mark.parametrize("moving", [True, False])
def test_the_mission_log_says_whether_stop_cancelled_a_motion(tmp_path, moving):
    service, world, client = gateway(tmp_path, zone=list(ZONES)[0], envelope=lambda: parse(SHIPPED))
    world.request_stop = lambda: moving
    mission = client.post("/api/agent/missions", json={"text": "find the red chair"}).get_json()["id"]
    assert client.post(f"/api/missions/{mission}/stop").status_code == 200
    lines = client.get(f"/api/missions/{mission}/events?since=0").get_data(as_text=True)
    assert '"kind": "stop_sent"' in lines and f'"motion": {str(moving).lower()}' in lines

