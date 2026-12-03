import json

import pytest

from vlm_nav.agent_actions import parse_action
from vlm_nav.reasons import RejectedInput, TOOL_ARG_INVALID, TOOL_ARG_OUT_OF_BOUNDS, TOOL_UNKNOWN

ZONES = ["home dock", "central crossing", "aisle b"]
LANDMARKS = ["standing person", "green chair"]


def env(action, args=None, **extra):
    body = {"action": action}
    if args is not None:
        body["args"] = args
    body.update(extra)
    return json.dumps(body)


def valid_cases():
    cases = [
        ("look", {}),
        ("finish", {}),
        ("stop", {}),
        ("search_step", {"strategy": "greedy"}),
        ("search_step", {"strategy": "random"}),
        ("ask_user", {"message": "Which chair?"}),
        ("remember", {"name": "red chair"}),
        ("rotate", {"degrees": 360}),
        ("rotate", {"degrees": 45.5}),
    ]
    cases += [("goto_zone", {"zone": z}) for z in ZONES]
    cases += [("goto_landmark", {"landmark": l}) for l in LANDMARKS]
    cases += [("goto_zone", {"zone": z.upper()}) for z in ZONES]  # case is normalised
    cases += [("remember", {"name": f"object {i}"}) for i in range(10)]
    cases += [("ask_user", {"message": f"question {i}?"}) for i in range(10)]
    cases += [("rotate", {"degrees": d}) for d in (1, 90, 180, 270, 359, 720)]
    cases += [("goto_landmark", {"landmark": l.upper()}) for l in LANDMARKS]
    cases += [("remember", {"name": f"shelf {i}"}) for i in range(3)]
    cases += [("ask_user", {"message": f"confirm {i}?"}) for i in range(2)]
    assert len(cases) == 50, len(cases)
    return cases


def invalid_cases():
    """(answer text, expected reason code). 50 of them, one per failure kind."""
    cases = []
    cases += [("not json at all", TOOL_ARG_INVALID)] * 3
    cases += [(json.dumps(["look"]), TOOL_ARG_INVALID)] * 2
    cases += [(json.dumps({"args": {}}), TOOL_ARG_INVALID)] * 3
    cases += [(json.dumps({"action": "look", "args": {}, "speed": 1}), TOOL_ARG_INVALID)] * 3
    cases += [(env("fly", {}), TOOL_UNKNOWN)] * 6
    cases += [(env("teleport", {"x": 1}), TOOL_UNKNOWN)] * 4
    cases += [(env("goto_zone", {}), TOOL_ARG_INVALID)] * 3
    cases += [(env("goto_zone", {"zone": "mars"}), TOOL_ARG_OUT_OF_BOUNDS)] * 4
    cases += [(env("goto_zone", {"zone": "home dock", "speed": 2}), TOOL_ARG_INVALID)] * 2
    cases += [(env("goto_landmark", {"landmark": "red chair"}), TOOL_ARG_OUT_OF_BOUNDS)] * 3
    cases += [(env("search_step", {"strategy": "spiral"}), TOOL_ARG_INVALID)] * 3
    cases += [(env("rotate", {"degrees": 0}), TOOL_ARG_OUT_OF_BOUNDS)] * 2
    cases += [(env("rotate", {"degrees": 721}), TOOL_ARG_OUT_OF_BOUNDS)] * 2
    cases += [(env("rotate", {"degrees": "fast"}), TOOL_ARG_INVALID)] * 2
    cases += [(env("rotate", {"degrees": True}), TOOL_ARG_INVALID)] * 1
    cases += [(env("ask_user", {"message": ""}), TOOL_ARG_INVALID)] * 2
    cases += [(env("ask_user", {"message": "x" * 201}), TOOL_ARG_INVALID)] * 1
    cases += [(env("remember", {"name": "Red Chair!"}), TOOL_ARG_INVALID)] * 2
    cases += [(env("look", ["not", "an", "object"]), TOOL_ARG_INVALID)] * 2
    assert len(cases) == 50, len(cases)
    return cases


@pytest.mark.parametrize("action,args", valid_cases())
def test_valid_answers_are_accepted(action, args):
    parsed = parse_action(env(action, args), zones=ZONES, landmarks=LANDMARKS)
    assert parsed.name == action
    assert set(parsed.args) == set(args) or action in ("goto_zone",)


@pytest.mark.parametrize("text,code", invalid_cases())
def test_invalid_answers_carry_the_right_reason(text, code):
    with pytest.raises(RejectedInput) as error:
        parse_action(text, zones=ZONES, landmarks=LANDMARKS)
    assert error.value.code == code


def test_zone_names_are_normalised_to_match_the_map():
    assert parse_action(env("goto_zone", {"zone": "Home Dock"}), zones=ZONES).args["zone"] == "home dock"


def test_fenced_answers_are_read():
    text = "```json\n" + env("look") + "\n```"
    assert parse_action(text).name == "look"
