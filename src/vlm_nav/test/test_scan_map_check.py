"""The lidar-against-map rule (docs/scan_map_check.md): the score, the health rule, and what a mission does with it."""
import math
from types import SimpleNamespace

import numpy as np
import pytest

from vlm_nav.localization import LocalizationHealth
from vlm_nav.mission import State
from vlm_nav.mission_service import MissionService
from vlm_nav.scan_match import MapMatcher

# A 10 m x 6 m room at 5 cm per cell, origin at (0, 0): walls on all four sides.
RES, W, H = 0.05, 200, 120


def room():
    grid = np.zeros((H, W), dtype=np.int16)
    grid[[0, -1], :] = 100
    grid[:, [0, -1]] = 100
    return MapMatcher(grid.ravel(), width=W, height=H, resolution=RES, origin_x=0.0, origin_y=0.0)


def scan_from(x, y, yaw, beams=180):
    """Exact ranges to the room's walls from (x, y, yaw)."""
    ranges = []
    for i in range(beams):
        a = yaw + i * 2 * math.pi / beams
        c, s = math.cos(a), math.sin(a)
        hits = []
        if abs(c) > 1e-9:
            hits.append(((W * RES - RES / 2 if c > 0 else RES / 2) - x) / c)
        if abs(s) > 1e-9:
            hits.append(((H * RES - RES / 2 if s > 0 else RES / 2) - y) / s)
        ranges.append(min(hits))
    return ranges


def score(pose, ranges, mount=(0.0, 0.0, 0.0)):
    return room().score(pose, mount=mount, ranges=ranges, angle_min=0.0, angle_increment=2 * math.pi / len(ranges),
                        range_min=0.1, range_max=30.0)


def test_a_scan_drawn_where_it_was_taken_fits():
    assert score((3.0, 2.0, 0.4), scan_from(x=3.0, y=2.0, yaw=0.4)) > 0.95


def test_the_same_scan_drawn_a_metre_away_does_not():
    assert score((4.0, 3.0, 0.4), scan_from(x=3.0, y=2.0, yaw=0.4)) < 0.55


def test_the_same_scan_drawn_turned_does_not():
    assert score((3.0, 2.0, 0.4 + math.pi / 2), scan_from(x=3.0, y=2.0, yaw=0.4)) < 0.55


def test_the_lidar_mount_is_applied():
    ranges = scan_from(x=3.0, y=2.0, yaw=math.pi / 2)
    assert score((3.0, 2.0, 0.0), ranges, mount=(0.0, 0.0, math.pi / 2)) > 0.95


def test_too_few_returns_say_nothing():
    assert score((3.0, 2.0, 0.0), [math.inf] * 150 + [2.0] * 30) is None


def test_beams_that_end_off_the_map_count_against_the_fit():
    assert score((100.0, 100.0, 0.0), [2.0] * 180) == 0.0


def feed(health, scores, start=0.0, step=0.5):
    for i, value in enumerate(scores):
        health.observe_scan(start + i * step, value)


def test_a_fit_that_stays_low_is_a_fault():
    h = LocalizationHealth()
    feed(h, [0.1] * 5)
    assert "lidar does not match the map" in h.fault


@pytest.mark.parametrize("scores", [[0.1, 0.1, 0.1], [0.1, 0.1, 0.9, 0.1, 0.1], [0.6] * 20, [None] * 20])
def test_a_short_dip_a_good_fit_or_no_opinion_is_not(scores):
    h = LocalizationHealth()
    feed(h, scores)
    assert h.fault == ""


def test_two_low_scans_far_apart_are_not_a_fault():
    h = LocalizationHealth()
    feed(h, [0.1, 0.1], step=10.0)
    assert h.fault == ""


def test_confirming_the_position_restarts_the_count():
    h = LocalizationHealth()
    feed(h, [0.1] * 5)
    h.acknowledge(2.5)
    feed(h, [0.1] * 3, start=2.5)
    assert h.fault == ""


def test_the_dip_of_a_moving_robot_is_not_a_fault_but_the_same_fit_at_a_stop_is():
    h = LocalizationHealth()
    feed(h, [0.45] * 20)
    assert h.fault == ""
    assert "lidar does not match" in arrival(h, [0.45] * 3)


def test_scans_from_while_the_robot_was_braking_do_not_count():
    assert arrival(LocalizationHealth(), [0.2, 0.2, 0.9, 0.9, 0.9], settle_s=1.0) == ""


def arrival(health, scores_after, settle_s=0.0):
    """Run the arrival check with `scores_after` arriving one by one, 0.5 s apart, after the robot arrived at t=10."""
    now, waiting = [10.0], list(scores_after)

    def pause(_seconds):
        now[0] += 0.5
        if waiting:
            health.observe_scan(now[0], waiting.pop(0))

    return health.arrival_verdict(lambda: now[0], pause, settle_s=settle_s)


def test_arrival_with_a_good_fit_passes():
    assert arrival(LocalizationHealth(), [0.9, 0.85, 0.92]) == ""


def test_arrival_with_a_bad_fit_is_refused_and_latched():
    h = LocalizationHealth()
    assert "lidar does not match" in arrival(h, [0.2, 0.3, 0.25])
    assert h.fault


def test_one_bad_scan_among_good_ones_does_not_refuse_arrival():
    assert arrival(LocalizationHealth(), [0.9, 0.1, 0.88]) == ""


def test_scans_from_before_the_arrival_do_not_count():
    h = LocalizationHealth()
    feed(h, [0.95] * 5, start=5.0)
    assert "lidar does not match" in arrival(h, [0.2, 0.3, 0.25])


def test_arrival_with_no_scans_at_all_is_refused():
    assert "no lidar scan" in arrival(LocalizationHealth(), [])


def test_arrival_where_the_lidar_sees_too_little_to_judge_passes():
    assert arrival(LocalizationHealth(), [None, None, None]) == ""


@pytest.mark.parametrize("fault, expected", [("LOCALIZATION_LOST", State.PAUSED), ("", State.REPORTING)])
def test_a_localization_fault_on_the_way_home_pauses_instead_of_reporting(tmp_path, fault, expected):
    executor = SimpleNamespace(go_home=lambda: not fault, last_navigate_fault=fault, last_navigate_note="lost")
    service = MissionService(tmp_path, executor)
    mission = service.create("check")
    mission.move(State.PLANNING)
    mission.move(State.APPROVING)
    service.approve(mission.id)
    assert service.run(mission.id).state is expected
