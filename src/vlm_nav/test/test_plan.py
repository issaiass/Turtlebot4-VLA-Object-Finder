import json

import numpy as np
import pytest

from vlm_nav.plan import OccupancyView, ProposedStop, parse_plan, planning_prompt, validate_route, validate_stop
from vlm_nav.reasons import (
    RejectedInput,
    PLAN_SCHEMA_INVALID,
    WAYPOINT_OUT_OF_BOUNDS,
    WAYPOINT_UNKNOWN_CELL,
    WAYPOINT_TOO_CLOSE_TO_WALL,
    WAYPOINT_UNREACHABLE,
)

ZONES = {"aisle A": (1.0, 0.0, 0.0), "aisle B": (-1.0, 2.0, 1.57), "dock": (-3.0, -1.0, 0.0)}


def test_prompt_lists_zones_and_asks_for_json_only():
    prompt = planning_prompt("check aisle A then dock", list(ZONES), "en")
    assert "aisle A" in prompt and "dock" in prompt and "Return only JSON" in prompt


def test_valid_plan_maps_zones_to_table_poses():
    text = json.dumps({"stops": [{"zone": "aisle A", "reason": "look for chairs"}, {"zone": "dock"}]})
    stops = parse_plan(text, ZONES)
    assert stops[0] == ProposedStop(1.0, 0.0, 0.0, "look for chairs")
    assert stops[1] == ProposedStop(-3.0, -1.0, 0.0, "")


def test_fenced_json_is_accepted():
    text = "```json\n" + json.dumps({"stops": [{"zone": "dock"}]}) + "\n```"
    assert len(parse_plan(text, ZONES)) == 1


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        json.dumps({"stops": []}),
        json.dumps({"stops": [{"zone": "mars"}]}),
        json.dumps({"stops": [{"reason": "no zone"}]}),
        json.dumps({"stops": [{"zone": "dock", "x": 9}]}),
        json.dumps({"stops": [{"zone": "dock"}] * 13}),
        json.dumps(["dock"]),
    ],
)
def test_bad_plans_are_rejected_with_schema_code(text):
    with pytest.raises(RejectedInput) as error:
        parse_plan(text, ZONES)
    assert error.value.code == PLAN_SCHEMA_INVALID


def make_view():
    # 10 x 10 cells at 0.5 m. Row 0 and column 0 are walls; row 9 is unknown; cell (5,5) is an obstacle.
    grid = np.zeros((10, 10), dtype=np.int16)
    grid[0, :] = 100
    grid[:, 0] = 100
    grid[9, :] = -1
    grid[5, 5] = 100
    return OccupancyView(grid.ravel(), 10, 10, 0.5, 0.0, 0.0)


def test_stop_in_free_space_is_accepted():
    view = make_view()
    validate_stop(ProposedStop(2.25, 1.25, 0, ""), view, clearance=0.4)


def test_stop_outside_map_is_rejected():
    with pytest.raises(RejectedInput) as error:
        validate_stop(ProposedStop(9.0, 1.0, 0, ""), make_view(), 0.4)
    assert error.value.code == WAYPOINT_OUT_OF_BOUNDS


def test_stop_in_unknown_space_is_rejected():
    with pytest.raises(RejectedInput) as error:
        validate_stop(ProposedStop(2.25, 4.75, 0, ""), make_view(), 0.4)
    assert error.value.code == WAYPOINT_UNKNOWN_CELL


def test_stop_inside_obstacle_is_rejected():
    with pytest.raises(RejectedInput) as error:
        validate_stop(ProposedStop(2.75, 2.75, 0, ""), make_view(), 0.4)
    assert error.value.code == WAYPOINT_TOO_CLOSE_TO_WALL


def test_stop_too_close_to_wall_is_rejected():
    with pytest.raises(RejectedInput) as error:
        validate_stop(ProposedStop(0.75, 2.25, 0, ""), make_view(), clearance=0.6)
    assert error.value.code == WAYPOINT_TOO_CLOSE_TO_WALL


def test_route_legs_are_checked_for_reachability():
    view = make_view()
    stops = [ProposedStop(2.25, 1.25, 0, "a"), ProposedStop(3.25, 2.25, 0, "b")]
    accepted = validate_route(stops, view, 0.4, start=(1.0, 1.0), reachable=lambda a, b: True)
    assert accepted == stops
    with pytest.raises(RejectedInput) as error:
        validate_route(stops, view, 0.4, start=(1.0, 1.0), reachable=lambda a, b: b.x < 3.0)
    assert error.value.code == WAYPOINT_UNREACHABLE


def test_labels_are_read_lower_cased_and_deduplicated():
    from vlm_nav.plan import parse_labels

    assert parse_labels('{"labels": ["Red Chair", "green crate", "red chair"]}') == ["red chair", "green crate"]


@pytest.mark.parametrize("text", ["not json", '{"labels": "chair"}', '{"labels": [5, "bad!"]}', "[]"])
def test_unusable_label_answers_give_no_labels(text):
    from vlm_nav.plan import parse_labels

    assert parse_labels(text) == []


def test_labels_prompt_asks_for_json_and_allows_none():
    from vlm_nav.plan import labels_prompt

    prompt = labels_prompt("check the dock")
    assert prompt.startswith("List the objects") and "empty list" in prompt
