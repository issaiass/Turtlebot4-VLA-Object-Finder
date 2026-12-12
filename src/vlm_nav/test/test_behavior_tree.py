"""30-B: the project behaviour tree (src/vlm_nav_bringup/config/behavior_trees/vlm_navigate_to_pose.xml)."""
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

CONFIG = Path(__file__).resolve().parents[2] / "vlm_nav_bringup" / "config"
TREE = ET.parse(CONFIG / "behavior_trees" / "vlm_navigate_to_pose.xml").getroot()
STOCK_NODES = {  # the Nav2 Jazzy and BehaviorTree.CPP nodes the tree may use: nothing custom is built for it
    "BehaviorTree", "Sequence", "Fallback", "ReactiveFallback", "ForceSuccess", "PipelineSequence", "RecoveryNode",
    "RateController", "ControllerSelector", "PlannerSelector", "ComputePathToPose", "FollowPath", "ClearEntireCostmap",
    "WouldAPlannerRecoveryHelp", "WouldAControllerRecoveryHelp", "GoalUpdated", "Spin", "BackUp", "Wait", "root",
}


def node(name):
    found = [element for element in TREE.iter() if element.get("name") == name]
    assert len(found) == 1, f"{name}: {len(found)} nodes"
    return found[0]


def children(element):
    return [child.get("name") or child.tag for child in element]


def test_the_tree_uses_only_stock_nodes():
    assert {element.tag for element in TREE.iter()} <= STOCK_NODES


def test_the_look_comes_first_and_a_blocked_turn_does_not_fail_the_goal():
    top = node("LookThenGo")
    assert children(top)[:2] == ["LookBeforeMoving", "NavigateRecovery"]
    assert children(node("LookBeforeMoving")) == ["CheckGoalReachable", "LookAroundMayFail"]
    assert node("LookAroundMayFail").tag == "ForceSuccess" and node("LookAround") in list(node("LookAroundMayFail"))
    assert float(node("LookAround").get("spin_dist")) > 6.2  # a full turn


def test_the_goal_is_checked_before_the_turn():
    """An unreachable goal fails the tree before the robot moves."""
    assert node("CheckGoalReachable").tag == "ComputePathToPose"
    assert node("CheckGoalReachable").get("planner_id") == "GridBased"


def test_a_blocked_path_runs_clear_then_back_out_then_wait_then_turn():
    assert children(node("BackOutRound")) == ["ClearingActions", "BackOutMayFail", "WaitForClear", "TurnMayFail"]
    assert node("NavigateRecovery").get("number_of_retries") == "6"


def test_the_back_out_is_no_faster_than_the_envelope_allows():
    envelope = yaml.safe_load((CONFIG / "envelope.yaml").read_text())
    back_out = node("BackOut")
    assert float(back_out.get("backup_speed")) <= envelope["speed"]["back_out_mps"]
    assert 0.0 < float(back_out.get("backup_dist")) <= 0.5


def test_the_smoother_lets_the_back_out_move_and_no_faster_than_the_envelope():
    """With a minimum of 0.0 the smoother cut every reverse command: BackUp ran its 10 s and moved nothing."""
    nav2 = yaml.safe_load((CONFIG / "nav2.yaml").read_text())
    envelope = yaml.safe_load((CONFIG / "envelope.yaml").read_text())
    reverse = nav2["velocity_smoother"]["ros__parameters"]["min_velocity"][0]
    assert reverse <= -float(node("BackOut").get("backup_speed"))
    assert -reverse <= envelope["speed"]["back_out_mps"]


def test_the_back_out_may_fail_without_failing_the_round():
    assert node("BackOutMayFail").tag == "ForceSuccess" and node("BackOut") in list(node("BackOutMayFail"))
