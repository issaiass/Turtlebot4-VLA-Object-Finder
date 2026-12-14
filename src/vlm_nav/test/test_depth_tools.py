"""Plan 10.4: depth as read-only agent tools, the size check before a sighting counts as found, and the depth side."""
import json
import threading
import types
import urllib.parse
import urllib.request

import numpy as np
import pytest
from werkzeug.serving import make_server

from vlm_nav import depth_tools
from vlm_nav.agent_actions import DEPTH_TOOLS, action_prompt, parse_action
from vlm_nav.agent_bridge import create_bridge
from vlm_nav.agent_client import RemoteAgentExecutor
from vlm_nav.agent_loop import AgentLoop
from vlm_nav.mock_world import MockWorld, WorldExecutor, WorldObject
from vlm_nav.reasons import DEPTH_SIZE_IMPLAUSIBLE, RejectedInput

INTRINSIC = (221.765, 221.765, 160.0, 120.0)
FLOOR_ROWS = (121, 240)  # image rows below the horizon
# the camera 0.244 m up and 0.06 m behind the base origin, optical axis forward (x right, y down, z forward)
BASE_TO_CAMERA = np.array([[0.0, 0.0, 1.0, -0.06], [-1.0, 0.0, 0.0, 0.0], [0.0, -1.0, 0.0, 0.244],
                           [0.0, 0.0, 0.0, 1.0]])


def wall(distance, rows=240, cols=320):
    return np.full((rows, cols), distance, dtype=np.float32)


def floor_and_wall(wall_m):
    """A level floor seen from 0.244 m and a wall at wall_m: below the horizon the floor, above it the wall."""
    depth = wall(wall_m)
    for row in range(*FLOOR_ROWS):
        slope = (row - INTRINSIC[3]) / INTRINSIC[1]  # tan of the angle below the optical axis
        along_ray = 0.244 / slope * np.sqrt(1.0 + slope ** 2)
        depth[row, :] = min(wall_m, along_ray)
    return depth


def test_distance_ahead_is_the_nearest_tenth_of_the_strip_and_ignores_the_floor():
    assert depth_tools.distance_ahead(floor_and_wall(3.0)) == pytest.approx(expected=3.0, abs=0.01)
    depth = wall(3.0)
    depth[100:121, 150:171] = 1.2  # a box in the middle
    assert depth_tools.distance_ahead(depth) == pytest.approx(expected=1.2, abs=0.01)


def test_distance_ahead_is_none_without_valid_depth():
    assert depth_tools.distance_ahead(np.full((240, 320), np.nan, dtype=np.float32)) is None
    assert depth_tools.distance_ahead(wall(0.05)) is None  # closer than the sensor's minimum range


def test_the_way_ahead_is_clear_with_only_floor_and_a_far_wall():
    clear, nearest = depth_tools.clearance_ahead(floor_and_wall(5.0), INTRINSIC, BASE_TO_CAMERA, length_m=2.0)
    assert (clear, nearest) == (True, None)


def test_a_box_in_the_strip_blocks_it_and_one_beside_the_strip_does_not():
    depth = floor_and_wall(5.0)
    depth[100:140, 140:180] = 1.4  # a box straight ahead, 1.4 m
    clear, nearest = depth_tools.clearance_ahead(depth, INTRINSIC, BASE_TO_CAMERA, length_m=2.0)
    assert clear is False and nearest == pytest.approx(expected=1.34, abs=0.05)
    beyond_the_asked_length = depth_tools.clearance_ahead(depth, INTRINSIC, BASE_TO_CAMERA, length_m=1.0)
    assert beyond_the_asked_length[0] is True
    aside = floor_and_wall(5.0)
    aside[100:140, 280:315] = 1.4  # far to the right: about 0.8 m off the axis, outside the robot's width
    assert depth_tools.clearance_ahead(aside, INTRINSIC, BASE_TO_CAMERA, length_m=2.0)[0] is True


def test_an_image_with_no_valid_depth_is_not_called_clear():
    nothing = np.full((240, 320), np.nan, dtype=np.float32)
    assert depth_tools.clearance_ahead(nothing, INTRINSIC, BASE_TO_CAMERA, length_m=2.0) == (None, None)


def test_the_3d_map_lists_the_nearest_first_with_distance_and_bearing():
    objects = [{"label": "red chair", "x": 0.0, "y": 4.0}, {"label": "red chair", "x": 3.0, "y": 0.0},
               {"label": "blue barrel", "x": 1.0, "y": 0.0}]
    listed = depth_tools.nearest_objects(objects, pose=(0.0, 0.0), label="red chair")
    assert [(o["x"], round(o["distance_m"], ndigits=3), round(o["bearing_deg"], ndigits=1)) for o in listed] == [
        (3.0, 3.0, 0.0), (0.0, 4.0, 90.0)]
    assert depth_tools.nearest_objects(objects, pose=(0.0, 0.0), label="green crate") == []


@pytest.mark.parametrize("label, width, height, expected", [
    ("red chair", 0.76, 1.13, True), ("red chair", 4.0, 2.4, False), ("red chair", 0.05, 0.05, False),
    ("blue barrel", 0.6, 0.9, True), ("orange cone", 0.4, 0.6, True), ("orange cone", 2.0, 2.0, False),
    ("shelf", 9.0, 9.0, True), ("red chair", None, None, True)])
def test_a_measured_size_is_plausible_or_not_for_the_named_thing(label, width, height, expected):
    assert depth_tools.size_plausible(label, width, height) is expected


def test_a_surface_covering_one_side_of_the_box_is_found_and_the_far_side_comes_first():
    depth = wall(4.0)
    depth[:, 100:140] = 1.5  # a near surface on the left of the box
    box = (100, 60, 200, 160)
    assert depth_tools.occluder_side(box, depth) == -1
    depth = wall(4.0)
    depth[:, 170:200] = 1.5
    assert depth_tools.occluder_side(box, depth) == 1
    assert depth_tools.occluder_side(box, wall(4.0)) == 0  # nothing nearer
    points = [(1.0, 1.0, 0.0), (1.0, -1.0, 0.0)]  # left of the line robot -> spot (+x), then right of it
    kept = depth_tools.far_side_first(points, robot_xy=(0.0, 0.0), spot=(3.0, 0.0), occluder=0)
    assert kept == points
    covered_left = depth_tools.far_side_first(points, robot_xy=(0.0, 0.0), spot=(3.0, 0.0), occluder=-1)
    assert covered_left[0] == (1.0, -1.0, 0.0)  # step right, away from the nearer surface on the left
    covered_right = depth_tools.far_side_first(points, robot_xy=(0.0, 0.0), spot=(3.0, 0.0), occluder=1)
    assert covered_right[0] == (1.0, 1.0, 0.0)


# --- actions and prompt ---------------------------------------------------------------------------------------------
def test_the_depth_actions_are_parsed_with_checked_arguments():
    assert parse_action('{"action": "measure_distance"}').name == "measure_distance"
    assert parse_action('{"action": "check_clearance", "args": {"meters": 1.5}}').args == {"meters": 1.5}
    assert parse_action('{"action": "query_3d_map", "args": {"label": "red chair"}}').args == {"label": "red chair"}
    for bad in ('{"action": "check_clearance", "args": {"meters": 9}}',
                '{"action": "check_clearance", "args": {"meters": "far"}}',
                '{"action": "check_clearance", "args": {"meters": true}}', '{"action": "check_clearance"}',
                '{"action": "measure_distance", "args": {"meters": 1}}'):
        with pytest.raises(RejectedInput):
            parse_action(bad)


def test_the_prompt_names_the_depth_tools_only_when_they_are_offered():
    plain = action_prompt("find it", ["home"], [], "start", [])
    assert "Depth tools" not in plain
    offered = action_prompt("find it", ["home"], [], "start", [], depth_tools=DEPTH_TOOLS)
    assert "measure_distance" in offered and "check_clearance(meters" in offered and "query_3d_map(label" in offered


# --- the loop --------------------------------------------------------------------------------------------------------
ZONES = {"home dock": (0.0, 0.0)}


class DepthWorld(WorldExecutor):
    def __init__(self, decide, allowed, size=None):
        chair = WorldObject(label="red chair", x=1.0, y=0.0)
        world = MockWorld(zones=ZONES, viewpoints=[(3.0, 0.0)], objects=[chair], blocked=set(), home=(0.0, 0.0))
        super().__init__(world, (0.0, 0.0), decide)
        self.allowed, self.size, self.calls = allowed, size, []

    def envelope(self):
        return types.SimpleNamespace(max_steps=12, max_seconds=600, search_seconds=180, repeat_limit=3,
                                     corrections=2, zones=("home dock",), actions=self.allowed)

    def measure_distance(self):
        self.calls.append("measure")
        return 2.5

    def check_clearance(self, meters):
        self.calls.append(("clear", meters))
        return (True, None) if meters <= 1.0 else (False, 1.2)

    def query_3d_map(self, label):
        self.calls.append(("map", label))
        return [{"label": label, "x": 3.0, "y": 0.0, "z": 0.45, "distance_m": 3.0, "sightings": 2}]

    def look(self, label, attributes):
        found = super().look(label, attributes)
        if self.size:
            for hit in found:
                hit["width_m"], hit["height_m"] = self.size
        return found


BASE_ACTIONS = ("look", "search_step", "goto_zone", "goto_landmark", "rotate", "remember", "ask_user", "finish", "stop")


def scripted(answers):
    queue = list(answers)
    return lambda prompt: queue.pop(0) if queue else json.dumps({"action": "stop"})


def depth_call(name, **args):
    return json.dumps({"action": name, "args": args})


def test_depth_tools_run_without_moving_or_asking_and_say_their_answer_in_words():
    asked = []
    executor = DepthWorld(scripted([depth_call("measure_distance"), depth_call("check_clearance", meters=0.8),
                                    depth_call("check_clearance", meters=2.0),
                                    depth_call("query_3d_map", label="red chair"),
                                    depth_call("stop")]), BASE_ACTIONS + DEPTH_TOOLS)
    def approve(text, opened):
        asked.append(text)
        return "approve"

    loop = AgentLoop(executor, ["red chair"], max_steps=6, clock=lambda: 0.0, approve=approve)
    loop.run("find the red chair")
    said = {e["action"]: e["outcome"] for e in loop.log if e["kind"] == "act" and e["step"] > 0}
    assert said["measure_distance"] == "2.50 m to what is ahead"
    outcomes = [e["outcome"] for e in loop.log if e["kind"] == "act" and e["action"] == "check_clearance"]
    assert outcomes == ["the way ahead is clear for 0.8 m", "blocked: something 1.20 m ahead, within 2 m"]
    assert said["query_3d_map"].startswith("red chair at (3.0, 0.0), height 0.45 m, 3.0 m away (seen 2x)")
    assert executor.calls == ["measure", ("clear", 0.8), ("clear", 2.0), ("map", "red chair")]
    assert not any("measure" in text or "clearance" in text or "3d_map" in text for text in asked)  # nothing to approve
    assert executor.pose == (0.0, 0.0)  # the robot did not move


def test_a_tool_the_envelope_does_not_list_is_refused_and_never_offered():
    executor = DepthWorld(scripted([depth_call("measure_distance"), depth_call("stop")]), BASE_ACTIONS)
    loop = AgentLoop(executor, ["red chair"], max_steps=4, clock=lambda: 0.0)
    assert loop._offered_depth_tools() == ()
    loop.run("find the red chair")
    assert executor.calls == []
    assert any(e["kind"] == "rejected" and e["reason"] == "TOOL_UNKNOWN" for e in loop.log)


def test_an_implausible_size_is_refused_before_the_sighting_is_stored_and_only_when_the_check_is_on():
    def run(check, size):
        executor = DepthWorld(scripted([json.dumps({"action": "look"})]), BASE_ACTIONS, size=size)
        loop = AgentLoop(executor, ["red chair"], max_steps=3, clock=lambda: 0.0, size_check=check)
        loop.run("find the red chair")
        return loop

    wall_sized = run(check=True, size=(4.0, 2.4))
    assert "red chair" not in wall_sized.pending and "red chair" not in wall_sized.landmarks
    assert any(e["kind"] == "rejected" and e["reason"] == DEPTH_SIZE_IMPLAUSIBLE for e in wall_sized.log)
    off = run(check=False, size=(4.0, 2.4))
    assert not any(e.get("reason") == DEPTH_SIZE_IMPLAUSIBLE for e in off.log)
    chair_sized = run(check=True, size=(0.76, 1.13))
    assert not any(e.get("reason") == DEPTH_SIZE_IMPLAUSIBLE for e in chair_sized.log)


# --- the bridge ------------------------------------------------------------------------------------------------------
TOKEN = "test-token-0123456789"


class DepthRobot:
    pose = (0.0, 0.0)

    def measure_distance(self):
        return 1.75

    def check_clearance(self, meters):
        return (False, 0.9) if meters > 1.0 else (True, None)

    def query_3d_map(self, label):
        return [{"label": label, "x": 1.0, "y": 2.0, "z": 0.5, "distance_m": 2.2, "sightings": 1}]

    def stop_requested(self):
        return False


@pytest.fixture()
def remote():
    app = create_bridge(DepthRobot(), TOKEN, zones={"home dock": (0.0, 0.0)})
    server = make_server(host="127.0.0.1", port=0, app=app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    yield RemoteAgentExecutor(url, TOKEN, timeout=10), url
    server.shutdown()


def test_the_client_reaches_the_depth_tools_through_the_bridge(remote):
    client, _ = remote
    assert client.measure_distance() == 1.75
    assert client.check_clearance(0.5) == (True, None)
    assert client.check_clearance(2.0) == (False, 0.9)
    assert client.query_3d_map("red chair")[0]["z"] == 0.5


def test_the_bridge_refuses_a_clearance_outside_the_checked_range_and_wrong_tokens(remote):
    client, url = remote
    for meters in ("9", "0.1", "far"):
        request = urllib.request.Request(f"{url}/depth/clearance?{urllib.parse.urlencode({'meters': meters})}",
                                         headers={"X-Agent-Token": TOKEN})
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(request, timeout=10)
        assert refused.value.code == 400
    wrong = urllib.request.Request(url + "/depth/distance", headers={"X-Agent-Token": "wrong"})
    with pytest.raises(urllib.error.HTTPError) as denied:
        urllib.request.urlopen(wrong, timeout=10)
    assert denied.value.code in (401, 403)
