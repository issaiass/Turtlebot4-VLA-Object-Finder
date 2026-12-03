"""Epic 4: attributes and relations. Goal parsing (20 valid, 20 invalid) and the loop on the mock world."""

import json

import pytest

from vlm_nav.agent_goal import parse_goal, relation_holds, end_action_done, TargetSpec
from vlm_nav.agent_loop import AgentLoop
from vlm_nav.mock_world import MockWorld, WorldExecutor, WorldObject
from vlm_nav.reasons import RejectedInput, TASK_LANDMARK_UNKNOWN, TASK_SCHEMA_INVALID

ZONES = ["home dock", "central crossing"]
GRID = [(x, y) for x in (3.0, 6.0, 9.0, 12.0) for y in (0.0, 3.0, 6.0)]


def goal(**kw):
    return json.dumps(kw)


VALID_GOALS = [
    {"targets": [{"label": "standing person"}]},
    {"targets": [{"label": "red chair"}, {"label": "blue barrel"}]},
    {
        "targets": [
            {"label": "green chair"},
            {"label": "girl", "attributes": ["sitting"], "relation": "on", "relation_to": "green chair"},
        ]
    },
    {"targets": [{"label": "girl", "attributes": ["sitting"]}]},
    {"targets": [{"label": "red chair"}], "end_actions": [{"action": "goto_landmark", "landmark": "red chair"}]},
    {"targets": [{"label": "red chair"}], "end_actions": [{"action": "rotate", "degrees": 360}]},
    {"targets": [{"label": "red chair"}], "end_actions": [{"action": "goto_zone", "zone": "home dock"}]},
    {"targets": [{"label": "red chair"}, {"label": "green crate", "relation": "near", "relation_to": "red chair"}]},
    {"targets": [{"label": "person", "attributes": ["standing", "waving"]}]},
    {"targets": [{"label": "cone"}], "end_actions": [{"action": "rotate", "degrees": 90}]},
    {"targets": [{"label": "box"}, {"label": "cone"}]},
    {"targets": [{"label": "shelf 3"}]},
    {"targets": [{"label": "chair"}], "end_actions": [{"action": "goto_zone", "zone": "central crossing"}]},
    {"targets": [{"label": "a"}]},
    {"targets": [{"label": "red chair"}], "end_actions": [{"action": "rotate", "degrees": 720}]},
    {"targets": [{"label": "Red Chair"}]},
    {"targets": [{"label": "lamp"}, {"label": "desk", "relation": "near", "relation_to": "lamp"}]},
    {"targets": [{"label": "girl", "attributes": ["sitting"]}], "end_actions": [{"action": "rotate", "degrees": 45}]},
    {"targets": [{"label": "crate"}]},
    {"targets": [{"label": "pallet"}], "end_actions": [{"action": "goto_zone", "zone": "central crossing"}]},
]

INVALID_GOALS = [
    ("not json", TASK_SCHEMA_INVALID),
    ("[]", TASK_SCHEMA_INVALID),
    (goal(), TASK_SCHEMA_INVALID),
    (goal(targets=[]), TASK_SCHEMA_INVALID),
    (goal(targets=[{"label": "x"}] * 9), TASK_SCHEMA_INVALID),
    (goal(targets=[{"label": "girl", "colour": "red"}]), TASK_SCHEMA_INVALID),
    (goal(targets=[{"label": "girl", "attributes": ["a", "b", "c", "d", "e"]}]), TASK_SCHEMA_INVALID),
    (goal(targets=[{"label": "girl", "attributes": ["bad word!"]}]), TASK_SCHEMA_INVALID),
    (goal(targets=[{"label": "girl", "relation": "behind", "relation_to": "chair"}]), TASK_SCHEMA_INVALID),
    (goal(targets=[{"label": "girl", "relation": "on", "relation_to": "chair"}]), TASK_LANDMARK_UNKNOWN),
    (goal(targets=[{"label": "girl"}, {"label": "girl"}]), TASK_SCHEMA_INVALID),
    (goal(targets=[{"label": "red chair"}], end_actions=[{"action": "fly"}]), TASK_SCHEMA_INVALID),
    (
        goal(targets=[{"label": "red chair"}], end_actions=[{"action": "goto_landmark", "landmark": "blue barrel"}]),
        TASK_LANDMARK_UNKNOWN,
    ),
    (
        goal(targets=[{"label": "red chair"}], end_actions=[{"action": "goto_zone", "zone": "mars"}]),
        TASK_SCHEMA_INVALID,
    ),
    (goal(targets=[{"label": "red chair"}], end_actions=[{"action": "rotate", "degrees": 0}]), TASK_SCHEMA_INVALID),
    (goal(targets=[{"label": "red chair"}], end_actions=[{"action": "rotate", "degrees": 721}]), TASK_SCHEMA_INVALID),
    (goal(targets=[{"label": "red chair"}], end_actions=[{"action": "rotate", "degrees": True}]), TASK_SCHEMA_INVALID),
    (goal(targets=[{"label": "red chair"}], extra=1), TASK_SCHEMA_INVALID),
    (
        goal(targets=[{"label": "red chair"}], end_actions=[{"action": "goto_zone", "zone": "home dock", "x": 1}]),
        TASK_SCHEMA_INVALID,
    ),
    (goal(targets=["red chair"]), TASK_SCHEMA_INVALID),
    (goal(targets=[{"label": "chair!"}]), TASK_SCHEMA_INVALID),
    (
        goal(targets=[{"label": "girl", "attributes": ["sitting"], "relation": "on", "relation_to": "chair"}]),
        TASK_LANDMARK_UNKNOWN,
    ),
]


def test_there_are_twenty_valid_goals():
    assert len(VALID_GOALS) == 20


@pytest.mark.parametrize("spec", VALID_GOALS)
def test_valid_goals_parse(spec):
    parsed = parse_goal(json.dumps(spec), ZONES)
    assert parsed.targets


@pytest.mark.parametrize("text,code", INVALID_GOALS)
def test_invalid_goals_carry_the_reason(text, code):
    with pytest.raises(RejectedInput) as error:
        parse_goal(text, ZONES)
    assert error.value.code == code


def test_relation_is_checked_by_distance_not_by_the_model():
    spec = TargetSpec("girl on green chair", "girl", ("sitting",), "on", "green chair")
    anchor = {"x": 6.0, "y": 3.0}
    assert relation_holds(spec, {"x": 6.3, "y": 3.2}, anchor)
    assert not relation_holds(spec, {"x": 9.0, "y": 6.0}, anchor)


def test_rotation_counts_when_it_turned_at_least_as_far():
    from vlm_nav.agent_goal import EndAction

    wanted = EndAction("rotate", 360.0)
    assert end_action_done(wanted, ("rotate", 360.0))
    assert not end_action_done(wanted, ("rotate", 90.0))


def relation_policy(required_names):
    """Scripted stand-in for the model: remember what is in view, ask when candidates are ambiguous,
    search otherwise, and finish once every target is stored."""

    def decide(prompt):
        obs = next((l for l in prompt.splitlines() if l.startswith("Last observation:")), "")
        known = next((l for l in prompt.splitlines() if l.startswith("Known landmarks:")), "")
        if "candidates for" in obs:
            return json.dumps({"action": "ask_user", "args": {"message": "which girl do you mean?"}})
        if all(name in known for name in required_names):
            return json.dumps({"action": "finish", "args": {}})
        if " in view at" in obs:
            name = obs.split(" in view at")[0].replace("Last observation:", "").strip()
            name = name.split(";")[0].strip()
            return json.dumps({"action": "remember", "args": {"name": name}})
        if "no target in view" in obs or "moved to a new viewpoint" in obs or "start of mission" in obs:
            if "moved to a new viewpoint" in obs:
                return json.dumps({"action": "look", "args": {}})
            return json.dumps({"action": "search_step", "args": {"strategy": "greedy"}})
        return json.dumps({"action": "look", "args": {}})

    return decide


def run_goal(objects, goal_spec, max_steps=40):
    world = MockWorld(
        zones={"home dock": (0.0, 0.0), "central crossing": (6.0, 3.0)},
        viewpoints=GRID,
        objects=objects,
        home=(0.0, 0.0),
    )
    parsed = parse_goal(json.dumps(goal_spec), ZONES)
    names = [t.name for t in parsed.targets]
    executor = WorldExecutor(world, (0.0, 0.0), relation_policy(names))
    return AgentLoop(executor, parsed, max_steps=max_steps, clock=lambda: 0.0).run("mission")


def test_sitting_girl_on_the_green_chair_is_found_and_the_standing_girl_is_not():
    objects = [
        WorldObject("green chair", 6.0, 3.0),
        WorldObject("girl", 6.3, 3.2, frozenset({"sitting"})),
        WorldObject("girl", 9.0, 6.0, frozenset({"standing"})),
    ]
    report = run_goal(
        objects,
        {
            "targets": [
                {"label": "green chair"},
                {"label": "girl", "attributes": ["sitting"], "relation": "on", "relation_to": "green chair"},
            ]
        },
    )
    assert report.status == "done"
    assert report.landmarks["girl on green chair"]["x"] == pytest.approx(6.3)


def test_two_sitting_girls_near_the_chair_are_reported_not_guessed():
    objects = [
        WorldObject("green chair", 6.0, 3.0),
        WorldObject("girl", 6.2, 3.1, frozenset({"sitting"})),
        WorldObject("girl", 5.8, 2.9, frozenset({"sitting"})),
    ]
    report = run_goal(
        objects,
        {
            "targets": [
                {"label": "green chair"},
                {"label": "girl", "attributes": ["sitting"], "relation": "on", "relation_to": "green chair"},
            ]
        },
    )
    assert report.status == "asked"
    assert "girl on green chair" not in report.landmarks


def test_a_girl_far_from_the_chair_does_not_count_as_on_it():
    objects = [WorldObject("green chair", 6.0, 3.0), WorldObject("girl", 12.0, 6.0, frozenset({"sitting"}))]
    report = run_goal(
        objects,
        {
            "targets": [
                {"label": "green chair"},
                {"label": "girl", "attributes": ["sitting"], "relation": "on", "relation_to": "green chair"},
            ]
        },
        max_steps=25,
    )
    assert report.status in ("asked", "budget")
    assert "girl on green chair" not in report.landmarks


def test_finish_is_refused_until_the_final_action_is_done():
    objects = [WorldObject("red chair", 3.0, 0.0)]
    report = run_goal(
        objects,
        {"targets": [{"label": "red chair"}], "end_actions": [{"action": "rotate", "degrees": 360}]},
        max_steps=12,
    )
    assert report.status in ("asked", "budget")
    refused = [e for e in report.log if e["kind"] == "rejected" and e.get("reason", "").startswith("finish")]
    assert refused


def test_goal_prompt_separates_zones_from_landmarks():
    from vlm_nav.agent_goal import goal_prompt

    text = goal_prompt("find the red chair and come home", ["home dock", "central crossing"])
    assert "goto_zone" in text and "home dock" in text
    assert "goto_zone with a zone name" in text and "Example." in text


def test_a_zone_named_as_a_landmark_becomes_a_zone_step():
    from vlm_nav.agent_goal import parse_goal

    goal = parse_goal(
        '{"targets":[{"label":"red chair"}],"end_actions":[{"action":"goto_landmark","landmark":"home dock"}]}',
        ["home dock", "central crossing"],
    )
    assert goal.end_actions[0].action == "goto_zone"
    assert goal.end_actions[0].value == "home dock"


def test_a_zone_named_as_a_target_becomes_the_final_zone_step():
    from vlm_nav.agent_goal import parse_goal

    goal = parse_goal(
        '{"targets":[{"label":"red chair"},{"label":"home dock"}],"end_actions":[]}',
        ["home dock", "central crossing"],
    )
    assert [t.label for t in goal.targets] == ["red chair"]
    assert [(e.action, e.value) for e in goal.end_actions] == [("goto_zone", "home dock")]


def test_a_goal_made_only_of_zones_is_still_refused():
    from vlm_nav.agent_goal import parse_goal
    from vlm_nav.reasons import RejectedInput, TASK_SCHEMA_INVALID

    with pytest.raises(RejectedInput) as error:
        parse_goal('{"targets":[{"label":"home dock"}],"end_actions":[]}', ["home dock"])
    assert error.value.code == TASK_SCHEMA_INVALID
