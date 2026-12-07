"""A changed scene needs new data files and no code change (plan task 36-E.2). No robot, no model."""

from pathlib import Path

import pytest
import yaml

from vlm_nav.agent_bridge import load_zone_poses as load_zones
from vlm_nav.agent_goal import goal_prompt, read_goal
from vlm_nav.envelope import EnvelopeError, load_checked
from vlm_nav.reasons import TASK_LANDMARK_UNKNOWN, RejectedInput

ROOT = Path(__file__).resolve().parents[3]
SCENE2 = ROOT / "benchmark" / "scene2"
SIM = ROOT / "src" / "vlm_nav_sim"
FIRST_ZONES = ROOT / "src" / "vlm_nav_bringup" / "config" / "zones.yaml"


def test_the_second_scene_zones_load_and_the_envelope_follows_them():
    zones = load_zones(SCENE2 / "zones.yaml")
    assert set(zones) == {"loading bay", "charging station", "aisle 3"}
    assert load_checked(SCENE2 / "envelope.yaml", zones).zones == tuple(zones)


def test_the_envelope_of_one_scene_is_refused_with_the_zones_of_the_other():
    with pytest.raises(EnvelopeError, match="not in the zones file"):
        load_checked(SCENE2 / "envelope.yaml", load_zones(FIRST_ZONES))
    with pytest.raises(EnvelopeError, match="not in the zones file"):
        load_checked(ROOT / "src" / "vlm_nav_bringup" / "config" / "envelope.yaml", load_zones(SCENE2 / "zones.yaml"))


def test_the_prompt_and_the_goal_check_follow_the_zone_list():
    zones = list(load_zones(SCENE2 / "zones.yaml"))
    prompt = goal_prompt("find the toolbox and go to the charging station", zones)
    assert "charging station" in prompt and "home dock" not in prompt and "central crossing" not in prompt
    answer = '{"targets":[{"label":"toolbox"}],"end_actions":[{"action":"goto_zone","zone":"charging station"}]}'
    goal = read_goal("find the toolbox and go to the charging station", zones, lambda text: answer)
    assert [(e.action, e.value) for e in goal.end_actions] == [("goto_zone", "charging station")]


def test_a_zone_of_the_first_scene_is_not_a_zone_of_the_second():
    zones = list(load_zones(SCENE2 / "zones.yaml"))
    answer = '{"targets":[{"label":"toolbox"}],"end_actions":[{"action":"goto_zone","zone":"home dock"}]}'
    with pytest.raises(RejectedInput) as error:
        read_goal("find the toolbox and go to the home dock", zones, lambda text: answer)
    assert error.value.code == TASK_LANDMARK_UNKNOWN or "home dock" in error.value.message


@pytest.mark.parametrize("name", ["objects.yaml", "objects_heldout.yaml", "objects_scene2.yaml"])
def test_every_object_file_names_models_that_exist(name):
    entries = yaml.safe_load((SIM / "config" / name).read_text(encoding="utf-8"))["objects"]
    assert entries
    for entry in entries:
        assert (SIM / "worlds" / f"{entry['model']}.sdf").is_file(), entry
        assert isinstance(entry["x"], (int, float)) and isinstance(entry["y"], (int, float))


def test_the_default_objects_file_is_the_scene_of_the_benchmark_scenarios():
    entries = {e["model"].split("/")[-1]: (e["x"], e["y"]) for e in
               yaml.safe_load((SIM / "config" / "objects.yaml").read_text(encoding="utf-8"))["objects"]}
    for scenario in yaml.safe_load((ROOT / "benchmark" / "scenarios.yaml").read_text(encoding="utf-8"))["scenarios"]:
        truth = scenario["truth"]
        near = [name for name, (x, y) in entries.items() if abs(x - truth["x"]) < 0.01 and abs(y - truth["y"]) < 0.01]
        assert near or "person" in truth["name"], scenario["id"]  # the sitting person is part of the warehouse model
