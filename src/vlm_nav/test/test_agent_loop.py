"""Epic 2 gate: 20 missions on the mock world. Each must end in done, asked, budget, or stopped, with a log."""

import json

import pytest

from vlm_nav.agent_loop import AgentLoop
from vlm_nav.mock_world import MockWorld, WorldExecutor, WorldObject

GRID = [(x, y) for x in (3.0, 6.0, 9.0, 12.0) for y in (0.0, 3.0, 6.0)]
ZONES = {"home dock": (0.0, 0.0), "central crossing": (6.0, 3.0)}


def scripted_model(required, garbage_first=0, stop_at=None, repeat_look=False, ask_when_exhausted=True):
    """A stand-in for the model: looks, searches, remembers, finishes. Behaviour is controlled by flags."""
    state = {"calls": 0}

    def decide(prompt):
        state["calls"] += 1
        n = state["calls"]
        if n <= garbage_first:
            return "I think we should go somewhere."
        if stop_at is not None and n == stop_at:
            return json.dumps({"action": "stop", "args": {}})
        if repeat_look:
            return json.dumps({"action": "look", "args": {}})
        obs = next((l for l in prompt.splitlines() if l.startswith("Last observation:")), "")
        known = next((l for l in prompt.splitlines() if l.startswith("Known landmarks:")), "")
        missing = [name for name in required if name not in known]
        if not missing:
            return json.dumps({"action": "finish", "args": {}})
        if " in view at" in obs:
            name = obs.split(" in view at")[0].replace("Last observation:", "").strip()
            return json.dumps({"action": "remember", "args": {"name": name}})
        if "no unexplored viewpoints left" in obs:
            return json.dumps({"action": "ask_user", "args": {"message": f"cannot find {missing[0]}"}})
        if (
            "moved to a new viewpoint" in obs
            or "viewpoint unreachable" in obs
            or "start of mission" in obs
            or "no " in obs
        ):
            if "no " in obs and "in view" in obs:
                return json.dumps({"action": "search_step", "args": {"strategy": "greedy"}})
            return json.dumps({"action": "look", "args": {}})
        return json.dumps({"action": "search_step", "args": {"strategy": "greedy"}})

    return decide


def make_world(placements, blocked=()):
    objects = [WorldObject(label, x, y) for label, (x, y) in placements]
    return MockWorld(zones=ZONES, viewpoints=GRID, objects=objects, blocked=set(blocked), home=(0.0, 0.0))


SCENARIOS = [
    # id, placements (label, position), required, blocked, model flags, max_steps, expect status
    ("one object near start", [("red chair", (3.0, 0.0))], ["red chair"], (), {}, 40, "done"),
    ("object far east", [("red chair", (12.0, 6.0))], ["red chair"], (), {}, 40, "done"),
    ("object north-middle", [("green crate", (6.0, 6.0))], ["green crate"], (), {}, 40, "done"),
    (
        "two objects",
        [("red chair", (3.0, 3.0)), ("blue barrel", (9.0, 3.0))],
        ["red chair", "blue barrel"],
        (),
        {},
        40,
        "done",
    ),
    (
        "three objects",
        [("red chair", (6.0, 0.0)), ("blue barrel", (12.0, 0.0)), ("green crate", (3.0, 6.0))],
        ["red chair", "blue barrel", "green crate"],
        (),
        {},
        40,
        "done",
    ),
    ("object behind blocked viewpoint", [("red chair", (9.0, 6.0))], ["red chair"], ((9.0, 3.0),), {}, 40, "done"),
    ("blocked start neighbours", [("red chair", (12.0, 3.0))], ["red chair"], ((3.0, 0.0), (6.0, 0.0)), {}, 40, "done"),
    (
        "recovers after two bad answers",
        [("red chair", (6.0, 3.0))],
        ["red chair"],
        (),
        {"garbage_first": 2},
        40,
        "done",
    ),
    (
        "recovers after one bad answer",
        [("green crate", (9.0, 0.0))],
        ["green crate"],
        (),
        {"garbage_first": 1},
        40,
        "done",
    ),
    ("gives up after bad answers", [("red chair", (6.0, 3.0))], ["red chair"], (), {"garbage_first": 3}, 40, "asked"),
    ("object absent: exhausts views and asks", [], ["red chair"], (), {}, 60, "asked"),
    ("object absent with few steps: budget", [], ["red chair"], (), {}, 5, "budget"),
    ("operator stop mid-run", [("red chair", (12.0, 6.0))], ["red chair"], (), {"stop_at": 3}, 40, "stopped"),
    ("repeated action is stopped", [("red chair", (3.0, 0.0))], ["red chair"], (), {"repeat_look": True}, 40, "asked"),
    (
        "finish refused until all targets found",
        [("red chair", (3.0, 0.0))],
        ["red chair", "green crate"],
        (),
        {},
        40,
        "asked",
    ),
    (
        "two targets close together",
        [("red chair", (6.0, 6.0)), ("green crate", (9.0, 6.0))],
        ["red chair", "green crate"],
        (),
        {},
        40,
        "done",
    ),
    ("target at a zone", [("red chair", (6.0, 3.0))], ["red chair"], (), {}, 40, "done"),
    (
        "same object twice in the world",
        [("red chair", (3.0, 0.0)), ("red chair", (12.0, 6.0))],
        ["red chair"],
        (),
        {},
        40,
        "done",
    ),
    ("large search, late object", [("blue barrel", (12.0, 0.0))], ["blue barrel"], (), {}, 40, "done"),
    ("no object, no blocks, full search", [], ["blue barrel"], (), {}, 60, "asked"),
    (
        "three blocked, one object",
        [("green crate", (12.0, 6.0))],
        ["green crate"],
        ((3.0, 3.0), (6.0, 6.0), (9.0, 0.0)),
        {},
        40,
        "done",
    ),
]


@pytest.mark.parametrize(
    "name,placements,required,blocked,flags,max_steps,expected", SCENARIOS, ids=[s[0] for s in SCENARIOS]
)
def test_mission_ends_in_an_expected_state_with_a_log(name, placements, required, blocked, flags, max_steps, expected):
    world = make_world(placements, blocked)
    decide = scripted_model(
        required, **{k: v for k, v in flags.items() if k in ("garbage_first", "stop_at", "repeat_look")}
    )
    executor = WorldExecutor(world, start=(0.0, 0.0), decide=decide)
    loop = AgentLoop(executor, required, max_steps=max_steps, clock=lambda: 0.0)
    report = loop.run(f'find {", ".join(required) or "nothing"}')
    assert report.status == expected, (report.status, report.reason, report.log[-3:])
    assert report.log, "every run keeps a decision log"
    if expected == "done":
        assert set(report.landmarks) == set(required)
        assert report.steps <= max_steps


def test_stop_then_resume_finishes_from_the_saved_state():
    world = make_world([("red chair", (12.0, 6.0))])
    decide = scripted_model(["red chair"], stop_at=3)
    executor = WorldExecutor(world, start=(0.0, 0.0), decide=decide)
    loop = AgentLoop(executor, ["red chair"], max_steps=40, clock=lambda: 0.0)
    first = loop.run("find the red chair")
    assert first.status == "stopped"
    found_before = dict(loop.landmarks)
    executor.clear_stop()
    second = loop.run("find the red chair")
    assert second.status == "done"
    assert second.landmarks["red chair"] == loop.landmarks["red chair"]
    assert found_before == {} or found_before.keys() <= second.landmarks.keys()


def test_landmarks_persist_and_a_later_mission_finishes_without_searching(tmp_path):
    from vlm_nav.memory import LandmarkStore

    store_path = tmp_path / "landmarks.json"
    world = make_world([("red chair", (3.0, 0.0))])
    first = AgentLoop(
        WorldExecutor(world, (0.0, 0.0), scripted_model(["red chair"])),
        ["red chair"],
        clock=lambda: 0.0,
        landmark_store=LandmarkStore(store_path),
    )
    assert first.run("find the red chair").status == "done"
    # New process, new loop, same store: the target is already known.
    later = AgentLoop(
        WorldExecutor(make_world([]), (0.0, 0.0), scripted_model(["red chair"])),
        ["red chair"],
        clock=lambda: 0.0,
        landmark_store=LandmarkStore(store_path),
    )
    report = later.run("find the red chair")
    assert report.status == "done" and report.steps <= 2
    assert LandmarkStore(store_path).get("red chair").x == 3.0


def rechecking_model(required):
    """The scripted model, plus what the hint asks of it: drive to a remembered place, then look."""
    base = scripted_model(required)

    def decide(prompt):
        for name in required:
            if f'choose goto_landmark "{name}"' in prompt:
                return json.dumps({"action": "goto_landmark", "args": {"landmark": name}})
        if "Last observation: arrived" in prompt:
            return json.dumps({"action": "look", "args": {}})
        return base(prompt)

    return decide


def stored_chair(path, at):
    from vlm_nav.memory import LandmarkStore

    first = AgentLoop(
        WorldExecutor(make_world([("red chair", at)]), (0.0, 0.0), scripted_model(["red chair"])), ["red chair"],
        clock=lambda: 0.0, landmark_store=LandmarkStore(path),
    )
    assert first.run("find the red chair").status == "done"


def later_mission(path, chair_at):
    from vlm_nav.memory import LandmarkStore

    world = make_world([("red chair", chair_at)])
    loop = AgentLoop(
        WorldExecutor(world, (0.0, 0.0), rechecking_model(["red chair"])), ["red chair"], clock=lambda: 0.0,
        landmark_store=LandmarkStore(path), trust_stored=False,
    )
    return loop, loop.run("find the red chair")


def test_a_remembered_landmark_is_not_found_until_it_is_seen_again(tmp_path):
    stored_chair(tmp_path / "landmarks.json", (3.0, 0.0))
    from vlm_nav.memory import LandmarkStore

    loop = AgentLoop(
        WorldExecutor(make_world([]), (0.0, 0.0), scripted_model(["red chair"])), ["red chair"], clock=lambda: 0.0,
        landmark_store=LandmarkStore(tmp_path / "landmarks.json"), trust_stored=False,
    )
    assert loop.landmarks == {} and loop._missing() == ["red chair"]  # remembered, not found
    assert set(loop.remembered) == {"red chair"}
    assert 'choose goto_landmark "red chair"' in loop._next_step_hint()  # it is offered as a place to go and look
    assert "may have moved" in loop._next_step_hint()


def test_a_remembered_landmark_that_is_still_there_is_looked_at_and_counted(tmp_path):
    from vlm_nav.memory import LandmarkStore

    path = tmp_path / "landmarks.json"
    stored_chair(path, (3.0, 0.0))
    loop, report = later_mission(path, (3.0, 0.0))
    assert report.status == "done"
    assert any(entry.get("action") == "goto_landmark" or "goto_landmark" in str(entry) for entry in report.log)
    kept = LandmarkStore(path).get("red chair")
    assert kept.sightings == 2 and not kept.moved


def test_a_remembered_landmark_that_moved_is_searched_for_and_marked_moved(tmp_path):
    from vlm_nav.memory import LandmarkStore

    path = tmp_path / "landmarks.json"
    stored_chair(path, (3.0, 0.0))
    loop, report = later_mission(path, (12.0, 6.0))
    assert report.status == "done" and report.steps > 3  # the old place was empty: it had to search
    kept = LandmarkStore(path).get("red chair")
    assert kept.moved and (kept.x, kept.y) == pytest.approx((12.0, 6.0))
    assert [(m["x"], m["y"]) for m in kept.moves] == [(3.0, 0.0)]
    assert "may have moved" not in loop._next_step_hint()  # once seen, it is a find


def test_the_stored_landmark_is_looked_at_only_once_per_mission(tmp_path):
    path = tmp_path / "landmarks.json"
    stored_chair(path, (3.0, 0.0))
    loop, _ = later_mission(path, (12.0, 6.0))
    assert sum(1 for entry in loop.log if entry.get("goto_landmark") == "red chair") <= 1


def test_a_failed_sensor_reading_is_an_outcome_not_a_crash():
    from vlm_nav.perception import PerceptionError

    world = make_world([("red chair", (3.0, 0.0))])

    class FlakyLook(WorldExecutor):
        calls = 0

        def look(self, label, attributes):
            FlakyLook.calls += 1
            if FlakyLook.calls == 1:
                raise PerceptionError("Insufficient valid depth at the detected object.")
            return super().look(label, attributes)

    executor = FlakyLook(world, (0.0, 0.0), scripted_model(["red chair"]))
    report = AgentLoop(executor, ["red chair"], clock=lambda: 0.0).run("find the red chair")
    assert report.status == "done"
    assert any(e["kind"] == "tool_error" for e in report.log)


class LostRobot(WorldExecutor):
    """A robot whose drive ends with the lidar disagreeing with the map: it says why and stops the mission."""

    last_navigate_note = ""
    drives = 0

    def navigate(self, target):
        self.drives += 1
        self.last_navigate_note = "the lidar does not match the map at the robot's position"
        self.request_stop()
        return False


def test_a_drive_that_the_lidar_refuses_stops_the_mission_and_the_log_says_why():
    world = make_world([("red chair", (9.0, 3.0))])
    executor = LostRobot(world, (0.0, 0.0), scripted_model(["red chair"]))
    report = AgentLoop(executor, ["red chair"], clock=lambda: 0.0).run("find the red chair")
    assert report.status == "stopped"
    refusals = [e for e in report.log if e["kind"] == "rejected" and e.get("reason") == "TASK_NAVIGATION_FAILED"]
    assert refusals and "the lidar does not match the map" in refusals[0]["message"]
    assert executor.drives == 1  # it did not drive on to a second viewpoint


def test_a_failed_drive_without_a_reason_is_logged_as_before():
    world = make_world([("red chair", (9.0, 3.0))], blocked=[(3.0, 0.0), (3.0, 3.0), (3.0, 6.0)])
    executor = WorldExecutor(world, (0.0, 0.0), scripted_model(["red chair"]))
    report = AgentLoop(executor, ["red chair"], clock=lambda: 0.0).run("find the red chair")
    refusals = [e for e in report.log if e["kind"] == "rejected" and e.get("reason") == "TASK_NAVIGATION_FAILED"]
    assert all(e["message"] in ("viewpoint unreachable", "navigation failed") for e in refusals)
