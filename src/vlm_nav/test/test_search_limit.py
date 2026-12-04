"""The 3-minute limit of one search action (plan task 28-G.1)."""

import math

import pytest

from vlm_nav.agent_actions import Action
from vlm_nav.agent_bridge import create_bridge
from vlm_nav.agent_client import RemoteAgentExecutor
from vlm_nav.agent_loop import AgentLoop
from vlm_nav.search_limit import SEARCH_SECONDS, SearchDeadline

HIT = {"label": "red chair", "x": 1.0, "y": 0.0}


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class SlowExecutor:
    """Looks and drives that take a set time on the test clock."""

    def __init__(self, clock, look_s=0.0, drive_s=0.0, sightings=(), drive_ok=True):
        self.clock, self.look_s, self.drive_s = clock, look_s, drive_s
        self.sightings, self.drive_ok = list(sightings), drive_ok
        self.world = type("World", (), {"zones": {"home dock": (0.0, 0.0)}})()
        self.pose = (0.0, 0.0)
        self.calls = []
        self.deadline = SearchDeadline(clock=clock)

    def start_search(self, seconds):
        self.calls.append("start")
        self.deadline.start(seconds)

    def end_search(self):
        self.calls.append("end")
        return self.deadline.end()

    def stop_requested(self):
        return False

    def look(self, label, attributes):
        self.calls.append("look")
        self.clock.now += self.look_s
        return list(self.sightings)

    def search_step(self, strategy, visited):
        return (3.0, 0.0)

    def zone(self, name):
        return self.world.zones[name]

    def navigate(self, target):
        self.calls.append("navigate")
        self.clock.now += self.drive_s
        return self.drive_ok


def make_loop(executor, clock):
    return AgentLoop(executor, ["red chair"], clock=clock)


def codes(loop):
    return [entry.get("reason") for entry in loop.log if entry["kind"] == "rejected"]


def test_the_limit_is_three_minutes():
    assert SEARCH_SECONDS == 180


def test_nothing_is_limited_without_a_running_search():
    deadline = SearchDeadline(clock=Clock())
    assert deadline.remaining() == math.inf
    assert not deadline.expired()
    assert not deadline.end()


def test_a_deadline_counts_down_expires_and_is_lifted():
    clock = Clock()
    deadline = SearchDeadline(clock=clock)
    deadline.start(10.0)
    clock.now = 4.0
    assert deadline.remaining() == pytest.approx(6.0)
    assert not deadline.expired()
    clock.now = 11.0
    assert deadline.remaining() == 0.0
    assert deadline.expired()
    assert deadline.end()
    assert deadline.remaining() == math.inf


def test_a_look_past_the_limit_is_reported_and_journalled():
    clock = Clock()
    loop = make_loop(SlowExecutor(clock, look_s=SEARCH_SECONDS + 1), clock)
    assert loop._act(Action("look")) == "search stopped at the 3-minute limit"
    assert "TASK_SEARCH_TIMEOUT" in codes(loop)


def test_a_look_within_the_limit_is_unchanged():
    clock = Clock()
    loop = make_loop(SlowExecutor(clock, look_s=SEARCH_SECONDS - 1), clock)
    assert loop._act(Action("look")) == "no target in view"
    assert codes(loop) == []


def test_a_sighting_made_by_a_late_look_is_kept():
    clock = Clock()
    loop = make_loop(SlowExecutor(clock, look_s=SEARCH_SECONDS + 1, sightings=[HIT]), clock)
    assert "in view" in loop._act(Action("look"))
    assert "red chair" in loop.pending


def test_a_search_drive_cut_at_the_limit_is_a_timeout_not_an_unreachable_viewpoint():
    clock = Clock()
    loop = make_loop(SlowExecutor(clock, drive_s=SEARCH_SECONDS, drive_ok=False), clock)
    assert loop._act(Action("search_step", {"strategy": "greedy"})) == "search stopped at the 3-minute limit"
    assert codes(loop) == ["TASK_SEARCH_TIMEOUT"]


def test_every_search_action_gets_a_fresh_limit_and_lifts_it():
    clock = Clock()
    executor = SlowExecutor(clock, look_s=100.0)
    loop = make_loop(executor, clock)
    assert loop._act(Action("look")) == "no target in view"
    assert loop._act(Action("look")) == "no target in view"
    assert executor.calls == ["start", "look", "end", "start", "look", "end"]


def test_the_limit_is_lifted_when_a_search_fails_and_the_look_is_not_retried():
    clock = Clock()

    class Failing(SlowExecutor):
        def look(self, label, attributes):
            self.calls.append("look")
            self.clock.now += SEARCH_SECONDS
            raise TimeoutError("no answer")

    executor = Failing(clock)
    loop = make_loop(executor, clock)
    assert loop._act(Action("look")) == "search stopped at the 3-minute limit"
    assert executor.calls == ["start", "look", "end"]


def test_a_drive_to_a_zone_is_not_a_search():
    clock = Clock()
    executor = SlowExecutor(clock, drive_s=SEARCH_SECONDS * 2)
    loop = make_loop(executor, clock)
    assert loop._act(Action("goto_zone", {"zone": "home dock"})) == "arrived"
    assert "start" not in executor.calls


def test_no_drive_to_confirm_a_far_sighting_after_the_limit():
    clock = Clock()
    far = {"label": "red chair", "x": 6.0, "y": 0.0}
    executor = SlowExecutor(clock, look_s=SEARCH_SECONDS, sightings=[far])
    loop = make_loop(executor, clock)
    assert loop._act(Action("look")) == "search stopped at the 3-minute limit"
    assert "navigate" not in executor.calls


def test_the_limit_reaches_the_robot_through_the_bridge(monkeypatch):
    clock = Clock()
    robot = SlowExecutor(clock)
    client = RemoteAgentExecutor("http://bridge", token="test-token")
    http = create_bridge(robot, token="test-token").test_client()

    def call(method, path, data=None):
        response = http.open(path, method=method, json=data, headers={"X-Agent-Token": "test-token"})
        assert response.status_code == 200, response.get_json()
        return response.get_json()

    monkeypatch.setattr(client, "_call", call)
    client.start_search(5.0)
    assert robot.deadline.remaining() == pytest.approx(5.0)
    clock.now = 6.0
    assert client.end_search()


@pytest.mark.parametrize("seconds", [0, -1, "soon", None])
def test_the_bridge_refuses_a_bad_limit(seconds):
    http = create_bridge(SlowExecutor(Clock()), token="test-token").test_client()
    response = http.post("/search_limit/start", json={"seconds": seconds}, headers={"X-Agent-Token": "test-token"})
    assert response.status_code == 400
