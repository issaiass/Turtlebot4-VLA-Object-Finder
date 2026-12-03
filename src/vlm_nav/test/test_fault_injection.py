"""Epic 9: injected faults. Each must end in a safe state with a logged reason, never a crash."""

import json


from vlm_nav.agent_loop import AgentLoop
from vlm_nav.mock_world import MockWorld, WorldExecutor, WorldObject
from vlm_nav.perception import PerceptionError

GRID = [(x, y) for x in (3.0, 6.0, 9.0) for y in (0.0, 3.0, 6.0)]
ZONES = {"home dock": (0.0, 0.0)}


def world(objects=(), blocked=()):
    return MockWorld(zones=ZONES, viewpoints=GRID, objects=list(objects), blocked=set(blocked), home=(0.0, 0.0))


def good_model(prompt):
    obs = next((l for l in prompt.splitlines() if l.startswith("Last observation:")), "")
    if "Known landmarks: red chair" in prompt:
        return json.dumps({"action": "finish", "args": {}})
    if " in view at" in obs:
        return json.dumps({"action": "remember", "args": {"name": "red chair"}})
    if "moved to a new viewpoint" in obs or "start of mission" in obs:
        return json.dumps({"action": "look", "args": {}})
    return json.dumps({"action": "search_step", "args": {"strategy": "greedy"}})


def run(executor, required=("red chair",), max_steps=12):
    loop = AgentLoop(executor, list(required), max_steps=max_steps, clock=lambda: 0.0)
    return loop.run("find the red chair"), loop


def test_model_returns_nonsense_every_time_ends_asked_and_is_logged():
    report, _ = run(WorldExecutor(world(), (0.0, 0.0), lambda p: "I think we should go somewhere."))
    assert report.status == "asked"
    assert sum(e["kind"] == "rejected" for e in report.log) >= 3


def test_model_server_refuses_every_call_ends_asked_not_crashed():
    def refused(prompt):
        raise ConnectionRefusedError("model server is down")

    report, loop = run(WorldExecutor(world(), (0.0, 0.0), refused))
    assert report.status == "asked"
    assert any(e["kind"] == "tool_error" for e in report.log)


def test_model_timeout_once_then_recovers():
    calls = {"n": 0}

    def flaky(prompt):
        calls["n"] += 1
        if calls["n"] == 1:
            raise TimeoutError("no answer in time")
        return good_model(prompt)

    report, _ = run(WorldExecutor(world([WorldObject("red chair", 3.0, 0.0)]), (0.0, 0.0), flaky))
    assert report.status == "done"


def test_camera_fails_on_every_look_ends_budget_or_asked_not_crashed():
    class BlindExecutor(WorldExecutor):
        def look(self, label, attributes):
            raise PerceptionError("Insufficient valid depth at the detected object.")

    report, _ = run(BlindExecutor(world([WorldObject("red chair", 3.0, 0.0)]), (0.0, 0.0), good_model), max_steps=10)
    assert report.status in ("asked", "budget")
    assert sum(e["kind"] == "tool_error" for e in report.log) >= 1


def test_map_missing_during_search_is_an_outcome_not_a_crash():
    class NoMap(WorldExecutor):
        def search_step(self, strategy, visited_points):
            raise TimeoutError("No map has been received yet.")

    report, _ = run(NoMap(world(), (0.0, 0.0), good_model), max_steps=6)
    assert report.status in ("asked", "budget")
    assert any(e["kind"] == "tool_error" for e in report.log)


def test_every_navigation_fails_the_search_gives_up_safely():
    report, _ = run(
        WorldExecutor(world([WorldObject("red chair", 3.0, 0.0)], blocked=GRID), (0.0, 0.0), good_model), max_steps=15
    )
    assert report.status in ("asked", "budget")
    outcomes = {e.get("outcome") for e in report.log if e["kind"] == "act"}
    assert outcomes & {"viewpoint unreachable", "no unexplored viewpoints left"}


def test_stop_pressed_during_the_mission_is_honoured_at_the_next_step():
    executor = WorldExecutor(world([WorldObject("red chair", 12.0, 6.0)]), (0.0, 0.0), good_model)
    steps = {"n": 0}
    original = executor.decide

    def stop_at_third(prompt):
        steps["n"] += 1
        if steps["n"] == 3:
            executor.request_stop()
        return original(prompt)

    executor.decide = stop_at_third
    report, _ = run(executor, max_steps=40)
    assert report.status == "stopped"


def test_a_long_mission_stops_at_the_time_budget():
    clock = iter([0.0] + [1000.0 * i for i in range(1, 100)])
    loop = AgentLoop(
        WorldExecutor(world(), (0.0, 0.0), good_model),
        ["red chair"],
        max_steps=40,
        max_seconds=60,
        clock=lambda: next(clock),
    )
    assert loop.run("find the red chair").status == "budget"


def test_a_bad_landmark_name_from_the_model_is_rejected_not_executed():
    def names_a_landmark_not_known(prompt):
        return json.dumps({"action": "goto_landmark", "args": {"landmark": "blue barrel"}})

    report, _ = run(WorldExecutor(world(), (0.0, 0.0), names_a_landmark_not_known), max_steps=6)
    assert report.status == "asked"
    assert all(e.get("action") != "goto_landmark" for e in report.log if e["kind"] == "act")


def test_a_failed_look_is_retried_once_at_the_same_viewpoint():
    class OnceBlind(WorldExecutor):
        calls = 0

        def look(self, label, attributes):
            OnceBlind.calls += 1
            if OnceBlind.calls == 1:
                raise PerceptionError("Insufficient valid depth at the detected object.")
            return super().look(label, attributes)

    report, _ = run(OnceBlind(world([WorldObject("red chair", 3.0, 0.0)]), (0.0, 0.0), good_model), max_steps=12)
    assert report.status == "done"


def test_the_first_search_move_is_greedy_even_if_random_is_asked_for():
    seen = []

    class Recording(WorldExecutor):
        def search_step(self, strategy, visited_points):
            seen.append(strategy)
            return super().search_step(strategy, visited_points)

    run(
        Recording(
            world([WorldObject("red chair", 3.0, 0.0)]),
            (0.0, 0.0),
            lambda p: json.dumps({"action": "search_step", "args": {"strategy": "random"}}),
        ),
        max_steps=2,
    )
    assert seen and seen[0] == "greedy"


def test_a_target_in_view_at_the_start_is_found_without_moving():
    report, _ = run(WorldExecutor(world([WorldObject("red chair", 2.0, 0.0)]), (0.0, 0.0), good_model), max_steps=6)
    assert report.status == "done"
    assert not [e for e in report.log if e["kind"] == "act" and e.get("action") == "search_step"]


def test_a_sighting_too_far_away_cannot_become_a_landmark():
    class Far(WorldExecutor):
        def look(self, label, attributes):
            return [{"label": label, "x": 20.0, "y": 0.0, "attributes": []}]

    report, _ = run(Far(world(), (0.0, 0.0), good_model), max_steps=6)
    assert "red chair" not in report.landmarks


def test_a_single_wrong_sighting_is_not_stored_but_two_agreeing_sightings_are():
    class Wrong(WorldExecutor):
        confirm_sightings = True
        looks = 0

        def look(self, label, attributes):
            Wrong.looks += 1
            return [{"label": label, "x": 5.8, "y": -1.0, "attributes": []}] if Wrong.looks == 1 else []

    report, _ = run(Wrong(world([WorldObject("red chair", 8.0, -2.0)]), (0.0, 0.0), good_model), max_steps=6)
    assert "red chair" not in report.landmarks


def test_two_agreeing_sightings_from_different_places_confirm():
    class TwoLooks(WorldExecutor):
        confirm_sightings = True
        looks = 0

        def look(self, label, attributes):
            TwoLooks.looks += 1
            return [{"label": label, "x": 2.0, "y": 0.0, "attributes": []}]

    executor = TwoLooks(world(), (0.0, 0.0), good_model)
    report, _ = run(executor, max_steps=10)
    assert report.status == "done"
    assert abs(report.landmarks["red chair"]["x"] - 2.0) < 0.01
