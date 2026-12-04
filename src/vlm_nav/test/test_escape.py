"""Escape direction for a blocked spot (plan section 17, the pocket and back-out issue)."""

import math

import pytest

from vlm_nav.escape import FORWARD, REVERSE, STOP_RANGE_M, arc_minima, escape_direction, side_closing


def test_reverses_when_the_rear_is_clear():
    assert escape_direction(rear_min=1.0, front_min=0.1) == REVERSE


def test_drives_forward_when_only_the_front_is_clear():
    # The box-spot case: the robot is parked against an object behind it.
    assert escape_direction(rear_min=0.19, front_min=1.5) == FORWARD


def test_refuses_when_both_sides_are_blocked():
    assert escape_direction(rear_min=0.1, front_min=0.1) is None


def test_a_return_exactly_at_the_stop_range_counts_as_clear():
    assert escape_direction(rear_min=STOP_RANGE_M, front_min=0.0) == REVERSE


def test_rear_is_preferred_over_front_when_both_are_clear():
    assert escape_direction(rear_min=0.5, front_min=0.5) == REVERSE


# should_back_out (2026-12-01 review): back out only for a stuck start.
from vlm_nav.escape import MAX_BACKOUTS, STILL_M, should_back_out  # noqa: E402


def test_backs_out_after_an_aborted_drive_without_motion():
    assert should_back_out("aborted", moved_m=0.02, backouts_used=0)


def test_backs_out_after_a_rejected_drive_without_motion():
    assert should_back_out("rejected", moved_m=0.0, backouts_used=0)


def test_never_backs_out_after_a_canceled_drive():
    # The concurrent-client case: another Nav2 client's goal cancels this one.
    assert not should_back_out("canceled", moved_m=0.0, backouts_used=0)


def test_never_backs_out_after_a_timeout_or_stop():
    for outcome in ("timeout", "stopped", "not_ready", "succeeded"):
        assert not should_back_out(outcome, moved_m=0.0, backouts_used=0)


def test_no_back_out_when_the_robot_moved_during_the_failed_drive():
    assert not should_back_out("aborted", moved_m=STILL_M + 0.1, backouts_used=0)


def test_no_back_out_when_the_mission_allowance_is_used():
    assert not should_back_out("aborted", moved_m=0.0, backouts_used=MAX_BACKOUTS)


def test_unknown_motion_counts_as_moved():
    assert not should_back_out("aborted", moved_m=float("inf"), backouts_used=0)


def test_arcs_are_taken_in_the_robot_frame_not_the_scan_frame():
    # TurtleBot 4: the lidar is turned 90 degrees to the left, so scan angle +90 degrees points straight back.
    ranges = [9.0] * 360
    ranges[270] = 0.15  # scan angle +90 degrees
    rear, front, side = arc_minima(ranges=ranges, angle_min=-math.pi, angle_increment=math.radians(1),
                                   mount_yaw=math.pi / 2)
    assert (rear, front, side) == (0.15, 9.0, 9.0)


def test_arcs_ignore_unusable_returns_and_separate_the_sides():
    ranges = [float("inf"), 0.0, 0.3, 0.4]  # scan angles 0, 90, 180 and 270 degrees
    rear, front, side = arc_minima(ranges=ranges, angle_min=0.0, angle_increment=math.pi / 2, mount_yaw=math.pi / 2)
    assert (rear, front, side) == (9.0, 0.4, 0.3)


def test_back_out_stops_only_when_closing_on_something_beside():
    assert side_closing(start_min=0.6, now_min=0.22)
    assert not side_closing(start_min=0.22, now_min=0.22)  # started beside a wall and stays as far
    assert not side_closing(start_min=0.6, now_min=0.4)


# Wheel slip (2026-12-03): odometry alone cannot tell that the robot has not moved.
from vlm_nav.escape import SLIP_CHECK_M, lidar_progress, wheels_slipping  # noqa: E402

BEAMS, STEP = 360, math.radians(1.0)


def _scan_in_room(x, mount_yaw=math.pi / 2, wall_ahead=3.0, wall_behind=2.0):
    """Ranges seen from `x` metres along the heading, between a wall ahead and one behind."""
    ranges = []
    for index in range(BEAMS):
        angle = -math.pi + index * STEP + mount_yaw
        along = math.cos(angle)
        if along > 0.3:
            ranges.append((wall_ahead - x) / along)
        elif along < -0.3:
            ranges.append((wall_behind + x) / -along)
        else:
            ranges.append(float("inf"))
    return ranges


def _progress(before, after, direction):
    return lidar_progress(
        start_ranges=before, now_ranges=after, angle_min=-math.pi, angle_increment=STEP,
        mount_yaw=math.pi / 2, direction=direction,
    )


@pytest.mark.parametrize("direction", [REVERSE, FORWARD])
def test_the_lidar_measures_the_distance_driven(direction):
    progress = _progress(before=_scan_in_room(0.0), after=_scan_in_room(0.3 * direction), direction=direction)
    assert progress == pytest.approx(expected=0.3, abs=0.02)
    assert not wheels_slipping(odom_moved=0.3, progress=progress)


def test_an_unchanged_view_while_odometry_counts_is_wheel_slip():
    progress = _progress(before=_scan_in_room(0.0), after=_scan_in_room(0.0), direction=REVERSE)
    assert progress == pytest.approx(expected=0.0)
    assert wheels_slipping(odom_moved=SLIP_CHECK_M, progress=progress)
    assert not wheels_slipping(odom_moved=SLIP_CHECK_M / 2, progress=progress)  # too early to say


def test_without_returns_on_the_driving_axis_the_lidar_says_nothing():
    nothing = [float("inf")] * BEAMS
    assert _progress(before=nothing, after=nothing, direction=REVERSE) is None
    assert not wheels_slipping(odom_moved=1.0, progress=None)


# Low obstacles (2026-12-04): the depth layer's marks stop the back-out where the lidar sees nothing.
from vlm_nav.escape import (  # noqa: E402
    BODY_RADIUS_M,
    LOW_START_M,
    NO_RETURN_M,
    lethal_points,
    low_obstacle_clearance,
)


def clearance(points, direction, yaw=0.0, xy=(0.0, 0.0)):
    return low_obstacle_clearance(points=points, xy=xy, yaw=yaw, direction=direction)


def test_lethal_points_are_the_centres_of_obstacle_cells_only():
    data = [0, 100, -1, 99, 0, 100]
    points = lethal_points(data=data, width=3, height=2, resolution=0.5, origin_x=1.0, origin_y=2.0)
    assert points.tolist() == [[1.75, 2.25], [2.25, 2.75]]


def test_a_low_obstacle_behind_limits_reversing_only():
    points = [(-0.5, 0.0)]
    assert clearance(points, direction=REVERSE) == pytest.approx(0.5 - BODY_RADIUS_M)
    assert clearance(points, direction=FORWARD) == NO_RETURN_M


def test_low_obstacle_clearance_follows_the_robot_heading_and_position():
    # Facing +y at (2, 3): a mark at (2, 2.4) is straight behind.
    free = clearance([(2.0, 2.4)], direction=REVERSE, yaw=math.pi / 2, xy=(2.0, 3.0))
    assert free == pytest.approx(0.6 - BODY_RADIUS_M)


def test_a_low_obstacle_beside_the_path_is_ignored():
    assert clearance([(-0.5, BODY_RADIUS_M + 0.01)], direction=REVERSE) == NO_RETURN_M


def test_a_touching_low_obstacle_leaves_no_free_travel_toward_it():
    assert clearance([(-0.1, 0.0)], direction=REVERSE) == 0.0
    assert clearance([(-0.1, 0.0)], direction=FORWARD) == NO_RETURN_M


def test_no_marks_mean_no_limit():
    assert clearance([], direction=REVERSE) == NO_RETURN_M


def test_back_out_drives_forward_when_a_low_obstacle_is_behind():
    assert escape_direction(rear_min=1.0, front_min=1.0, rear_low=LOW_START_M - 0.01) == FORWARD


def test_back_out_stays_when_low_obstacles_block_both_sides():
    assert escape_direction(rear_min=1.0, front_min=1.0, rear_low=0.0, front_low=0.0) is None


def test_a_clear_depth_layer_does_not_override_the_lidar():
    assert escape_direction(rear_min=0.1, front_min=0.1, rear_low=NO_RETURN_M, front_low=NO_RETURN_M) is None
