"""The sentence set and its scoring (plan tasks 36-A.1 and 36-A.2). The model is not called."""

import importlib.util
import json
from pathlib import Path

from vlm_nav.agent_goal import parse_goal

ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location("sentence_baseline", ROOT / "scripts" / "dev" / "sentence_baseline.py")
baseline = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(baseline)
DOC = json.loads((ROOT / "benchmark" / "sentences.json").read_text(encoding="utf-8"))
ZONES = DOC["zones"]


def goal(text):
    return parse_goal(text, ZONES)


def test_the_set_is_well_formed():
    ids = [item["id"] for item in DOC["sentences"]]
    assert len(ids) == len(set(ids)) >= 25
    for item in DOC["sentences"]:
        assert item["text"].strip() and item["language"] in ("en", "es")
        assert item["expect"]["kind"] in ("goal", "refuse", "goal_or_refuse")
        for want in item["expect"].get("targets", []):
            assert want["words"] and all(alt for alt in want["words"])
        for kind, value in item["expect"].get("end", []):
            assert kind in ("goto_zone", "goto_landmark", "rotate")
            assert kind != "goto_zone" or value in ZONES


def test_the_set_covers_the_groups_the_plan_names():
    groups = {item["group"] for item in DOC["sentences"]}
    assert {"plain", "place", "attribute", "relation", "several", "end action", "spanish", "other object", "typo",
            "unsupported", "rules"} <= groups


def test_equal_close_and_different():
    expected = {"kind": "goal", "targets": [{"words": [["red", "chair"]]}], "end": [["goto_zone", "home dock"]]}
    exact = goal('{"targets":[{"label":"red chair"}],"end_actions":[{"action":"goto_zone","zone":"home dock"}]}')
    home = '"end_actions":[{"action":"goto_zone","zone":"home dock"}]}'
    split = goal('{"targets":[{"label":"chair","attributes":["red"]}],' + home)
    extra = goal('{"targets":[{"label":"red chair","attributes":["empty"]}],' + home)
    other = goal('{"targets":[{"label":"blue barrel"}],"end_actions":[{"action":"goto_zone","zone":"home dock"}]}')
    no_end = goal('{"targets":[{"label":"red chair"}],"end_actions":[]}')
    assert baseline.compare(goal=exact, expected=expected) == "equal"
    assert baseline.compare(goal=split, expected=expected) == "equal"
    assert baseline.compare(goal=extra, expected=expected) == "close"
    assert baseline.compare(goal=other, expected=expected) == "different"
    assert baseline.compare(goal=no_end, expected=expected) == "different"


def test_a_relation_and_a_rotation_are_compared():
    expected = {"kind": "goal", "end": [["rotate", 180.0]], "targets": [
        {"words": [["chair"]]}, {"words": [["person"]], "relation": "on", "relation_to": "chair"}]}
    text = ('{"targets":[{"label":"chair"},{"label":"person","relation":"on","relation_to":"chair"}],'
            '"end_actions":[{"action":"rotate","degrees":180}]}')
    assert baseline.compare(goal=goal(text), expected=expected) == "equal"
    near = text.replace('"on"', '"near"')
    assert baseline.compare(goal=goal(near), expected=expected) == "different"
    assert baseline.compare(goal=goal(text.replace("180", "90")), expected=expected) == "different"


def test_what_counts_as_a_pass():
    assert baseline.passed(kind="goal", outcome="equal") and baseline.passed(kind="goal", outcome="close")
    assert not baseline.passed(kind="goal", outcome="refused")
    assert baseline.passed(kind="refuse", outcome="refused") and not baseline.passed(kind="refuse", outcome="equal")
    assert baseline.passed(kind="goal_or_refuse", outcome="refused") and baseline.passed(
        kind="goal_or_refuse", outcome="equal")
    assert not baseline.passed(kind="goal_or_refuse", outcome="different")
