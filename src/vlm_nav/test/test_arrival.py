"""Plan 31-RP.2: a stop counts as done only when the robot is at it."""
import pytest

from vlm_nav.arrival import ARRIVAL_TOLERANCE_M, arrived, distance


def test_the_robot_at_the_stop_has_arrived():
    assert arrived(stop_xy=(1.0, 0.0), robot_xy=(1.1, 0.05))


def test_the_robot_1_1_m_short_has_not_arrived():  # the case found on 2026-12-10
    assert not arrived(stop_xy=(1.0, 0.0), robot_xy=(-0.02, 0.51))


@pytest.mark.parametrize("gap", [0.0, 0.2, ARRIVAL_TOLERANCE_M])
def test_within_the_tolerance_counts_as_arrived(gap):
    assert arrived(stop_xy=(0.0, 0.0), robot_xy=(gap, 0.0))


def test_just_outside_the_tolerance_is_not_arrived():
    assert not arrived(stop_xy=(0.0, 0.0), robot_xy=(ARRIVAL_TOLERANCE_M + 0.01, 0.0))


def test_distance_is_euclidean():
    assert distance(stop_xy=(0, 0), robot_xy=(3, 4)) == pytest.approx(5.0)
