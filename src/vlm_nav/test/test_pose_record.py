"""37-A.1: a recorded pose log becomes rows for the trajectory error (vlm_nav/pose_record.py)."""
import math
from pathlib import Path

import pytest
import yaml

from vlm_nav.pose_record import at, compose, inverse, rows, shadow_params

SLAM_YAML = Path(__file__).resolve().parents[2] / "vlm_nav_bringup" / "config" / "slam.yaml"


def approx(value):
    return pytest.approx(expected=value, abs=1e-9)


def test_a_pose_composed_with_its_inverse_is_the_origin():
    pose = (2.0, -1.0, 2.5)
    assert compose(pose, inverse(pose)) == approx((0.0, 0.0, 0.0))
    assert compose((1.0, 0.0, math.pi / 2), (1.0, 0.0, 0.0)) == approx((1.0, 1.0, math.pi / 2))


def test_interpolation_takes_the_short_way_round_and_holds_the_ends():
    samples = [[0.0, 0.0, 0.0, math.pi - 0.1], [1.0, 2.0, 0.0, -math.pi + 0.1]]
    x, _y, yaw = at(samples, t=0.5)
    assert x == approx(1.0) and abs(yaw) == approx(math.pi)
    assert at(samples, t=-1.0)[0] == 0.0 and at(samples, t=9.0)[0] == 2.0


def drive_log(published):
    """A straight drive at 1 m/s; odometry and truth in frames shifted against each other. `published` are map poses."""
    return {"odom": [[t / 10, t / 10, 0.0, 0.0] for t in range(21)],
            "truth": [[t / 10, t / 10 - 3.0, -1.0, 0.0] for t in range(21)],
            "amcl": [[t, t + 5.0 + error, 0.0, 0.0] for t, error in published]}


def test_an_old_pose_is_carried_forward_by_the_odometry():
    found = rows(drive_log(published=[(0.0, 0.0)]))
    assert found[-1]["amcl"] == approx((7.0, 0.0, 0.0))  # published once at the start, 2 m driven since
    assert found[-1]["truth"] == approx((-1.0, -1.0, 0.0))


def test_each_new_pose_replaces_the_correction():
    found = rows(drive_log(published=[(0.0, 0.0), (1.0, 0.5)]))
    assert found[5]["amcl"][0] == approx(5.5) and found[15]["amcl"][0] == approx(7.0)


def test_an_estimate_is_missing_until_it_publishes():
    found = rows(drive_log(published=[(1.0, 0.0)]))
    assert found[0]["amcl"] is None and found[-1]["amcl"] is not None
    assert all(row["slam"] is None for row in found)


def test_rows_are_thinned_to_the_rate_and_need_odometry():
    assert len(rows(drive_log(published=[]), rate_hz=5.0)) == 11
    assert rows({"truth": [[0.0, 0.0, 0.0, 0.0]]}) == []


@pytest.mark.parametrize("closing", [True, False])
def test_the_second_slam_instance_publishes_no_transform(closing):
    original = yaml.safe_load(SLAM_YAML.read_text(encoding="utf-8"))
    values = shadow_params(original, loop_closing=closing)["slam_shadow"]["ros__parameters"]
    assert values["transform_publish_period"] == 0.0 and values["map_frame"] == "slam_map"
    assert values["do_loop_closing"] is closing
    assert original["slam_toolbox"]["ros__parameters"]["map_frame"] == "map"  # the mapping mode is not changed


def test_the_instance_without_loop_closing_has_its_own_node_and_frame():
    original = yaml.safe_load(SLAM_YAML.read_text(encoding="utf-8"))
    found = shadow_params(original, loop_closing=False, node="slam_shadow_noloop", prefix="slam_noloop")
    values = found["slam_shadow_noloop"]["ros__parameters"]
    assert values["map_frame"] == "slam_noloop_map" and values["do_loop_closing"] is False
    assert values["transform_publish_period"] == 0.0


def test_both_slam_estimates_are_turned_into_rows():
    log = {"odom": [[0.0, 0, 0, 0], [10.0, 1, 0, 0]], "truth": [[1.0, 0.1, 0, 0], [2.0, 0.2, 0, 0]],
           "slam": [[0.5, 0, 0, 0]], "slam_noloop": [[0.5, 0.1, 0, 0]]}
    out = rows(log)
    assert out[0]["slam"] is not None and out[0]["slam_noloop"] is not None
    assert out[0]["slam_noloop"][0] > out[0]["slam"][0]
