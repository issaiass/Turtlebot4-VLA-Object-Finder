"""Which pose Nav2 steers by is decided by who publishes map -> odom (plan 37-F.1): one owner, never two, never none."""
import ast
import math
from pathlib import Path

import pytest
import yaml

from vlm_nav.pose_source import (DEFAULT_NAV_POSE, INITIAL_POSE, NAV_POSE_CHOICES, ekf_initial_state,
                                 localization_settings)

BRINGUP = Path(__file__).resolve().parents[2] / "vlm_nav_bringup"


def files():
    nav2 = yaml.safe_load((BRINGUP / "config/nav2.yaml").read_text())["amcl"]["ros__parameters"]
    ekf = yaml.safe_load((BRINGUP / "config/ekf.yaml").read_text())["ekf_filter_node"]["ros__parameters"]
    return nav2, ekf


@pytest.mark.parametrize("choice", NAV_POSE_CHOICES)
def test_exactly_one_node_publishes_the_transform(choice):
    nav2, ekf = files()
    settings = localization_settings(choice)
    amcl_on = settings["amcl"].get("tf_broadcast", nav2["tf_broadcast"])
    ekf_on = settings["ekf_needed"] and settings["ekf"].get("publish_tf", ekf["publish_tf"])
    assert [amcl_on, ekf_on].count(True) == 1
    assert (ekf_on is True) == (choice == "ekf")


def test_the_default_is_what_the_project_did_before():
    assert DEFAULT_NAV_POSE == "amcl"
    nav2, ekf = files()
    settings = localization_settings("amcl")
    assert nav2["tf_broadcast"] is True and ekf["publish_tf"] is False  # the files are the default
    assert "tf_broadcast" not in settings["amcl"] and settings["ekf"] == {} and settings["ekf_needed"] is False


def test_ekf_mode_turns_the_filter_on_even_if_ekf_false():
    assert localization_settings("ekf")["ekf_needed"] is True


def test_the_filter_starts_where_amcl_starts():
    """Without it the EKF would publish a pose of zero until AMCL's first pose arrived, and Nav2 would believe it."""
    settings = localization_settings("ekf")
    state = settings["ekf"]["initial_state"]
    nav2, _ = files()
    assert len(state) == 15
    assert (state[0], state[1]) == (settings["amcl"]["initial_pose.x"], settings["amcl"]["initial_pose.y"])
    assert math.isclose(state[5], nav2["initial_pose"]["yaw"], abs_tol=1e-9)
    assert all(value == 0.0 for index, value in enumerate(state) if index not in (0, 1, 5))


def test_the_published_transform_is_dated_ahead():
    """Without it Nav2 aborts drives with "extrapolation into the future" (3 of 18 in the first run with the EKF)."""
    ahead = localization_settings("ekf")["ekf"]["transform_time_offset"]
    assert 0.05 <= ahead <= 0.5
    assert "transform_time_offset" not in localization_settings("amcl")["ekf"]


def test_the_initial_pose_of_both_choices_is_the_same():
    amcl, ekf = localization_settings("amcl")["amcl"], localization_settings("ekf")["amcl"]
    assert amcl["initial_pose.x"] == ekf["initial_pose.x"] and amcl["initial_pose.y"] == ekf["initial_pose.y"]
    assert (INITIAL_POSE[0], INITIAL_POSE[1]) == (-3.0, -1.0)


def test_heading_is_wrapped():
    assert abs(ekf_initial_state((0.0, 0.0, 3 * math.pi))[5]) <= math.pi + 1e-9
    assert math.isclose(ekf_initial_state((0.0, 0.0, 2 * math.pi + 0.5))[5], b=0.5, abs_tol=1e-9)


def test_an_unknown_choice_is_refused():
    with pytest.raises(ValueError):
        localization_settings("both")


def test_the_launch_file_uses_the_settings_and_offers_the_argument():
    """The launch file cannot be imported here (no ROS), so its text is read: the argument, and the settings in use."""
    text = (BRINGUP / "launch/navigation.launch.py").read_text()
    ast.parse(text)
    assert "DeclareLaunchArgument('nav_pose'" in text
    assert "localization_settings(" in text and "pose_source['amcl']" in text and "pose_source['ekf']" in text
    assert "'initial_pose.x': -3.0" not in text  # one place for the start pose
