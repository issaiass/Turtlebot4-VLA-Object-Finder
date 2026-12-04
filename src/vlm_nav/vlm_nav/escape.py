"""Choose the way out of a blocked spot (plan section 17, the pocket and back-out issue).

Pure logic with no ROS imports, so it can be unit-tested. The robot agent calls it with the closest lidar
return in the rear arc and in the front arc.

Why both arcs: the back-out used to reverse only, and gave up whenever the rear arc was blocked. When the
robot is parked against an object behind it but the front is open, driving forward is the way out.

Low obstacles: the lidar cannot see what lies below it, so the depth layer's marks are checked as well (2026-12-04).

The lidar is not mounted facing forward (TurtleBot 4: turned 90 degrees to the left), so scan angles are moved
into the robot frame before the arcs are taken.
"""

import math

import numpy as np

REVERSE = -1
FORWARD = 1
STOP_RANGE_M = 0.2  # a return closer than this on the chosen side blocks that side
REAR_ARC_DEG = 120.0  # robot-frame angles at least this far from straight ahead are the rear
FRONT_ARC_DEG = 60.0  # and at most this far are the front; what lies between is the two sides
SIDE_STOP_M = 0.25  # a side return closer than this stops the back-out when it is also getting closer
SIDE_CLOSING_M = 0.02  # by at least this much since the back-out began
NO_RETURN_M = 9.0

# Low obstacles from the depth costmap layer (docs/depth_layer_design.md).
LETHAL = 100  # an obstacle cell in a published OccupancyGrid
BODY_RADIUS_M = 0.19  # the robot's body, about 0.17 m, plus a small margin; Nav2's planning radius is larger
LOW_START_M = 0.15  # a side with less free travel than this before a low obstacle is not worth choosing
LOW_STOP_M = 0.05  # stop the push when this little free travel is left

# Wheel slip (2026-12-03). A back-out once reversed against the low base of a cone, under the lidar: the wheels
# turned, odometry counted 1 m, the robot did not move and its position estimate drifted. So the distance is
# checked against what the lidar sees straight ahead and straight behind.
AXIS_ARC_DEG = 15.0  # beams this close to straight ahead or behind: on a flat surface their range changes by
MIN_AXIS_BEAMS = 8  # exactly the distance driven, whatever the surface's angle
SLIP_CHECK_M = 0.2  # odometry distance after which the lidar is asked
SLIP_SHARE = 0.4  # the lidar must show at least this share of the odometry distance

# When a back-out is allowed (2026-12-01 review). The back-out used to run after any failed drive,
# including a goal cancelled by another Nav2 client; six such back-outs moved the robot about 5 m.
START_FAILURES = frozenset({"rejected", "aborted"})  # the planner or controller could not start the drive
STILL_M = 0.3  # the robot counts as stuck when it moved less than this during the failed drive
MAX_BACKOUTS = 1  # per mission; reset when a mission starts (clear_stop)


def should_back_out(outcome, moved_m, backouts_used, max_backouts=MAX_BACKOUTS, still_m=STILL_M):
    """Return True only for a stuck start: a rejected or aborted drive, no motion, and back-outs left.

    `outcome` is the drive result name: succeeded, rejected, aborted, canceled, timeout, stopped, or not_ready.
    A canceled drive (operator stop or another client's goal) never backs out, and neither does a drive
    during which the robot moved, because the spot was then not the problem.
    """
    if outcome not in START_FAILURES:
        return False
    if backouts_used >= max_backouts:
        return False
    return moved_m < still_m


def escape_direction(rear_min, front_min, stop_range=STOP_RANGE_M, rear_low=NO_RETURN_M, front_low=NO_RETURN_M):
    """Return REVERSE when the rear is clear, FORWARD when only the front is clear, else None.

    The rear is preferred because the back-out was the tested path. A side counts as clear when its
    closest lidar return is at least `stop_range` metres away and the robot can travel at least
    LOW_START_M before a low obstacle (`rear_low`, `front_low`, from low_obstacle_clearance).
    """
    if rear_min >= stop_range and rear_low >= LOW_START_M:
        return REVERSE
    if front_min >= stop_range and front_low >= LOW_START_M:
        return FORWARD
    return None


def lethal_points(data, width, height, resolution, origin_x, origin_y):
    """Centres (x, y) of the obstacle cells of an unrotated occupancy grid, as an array of shape (n, 2)."""
    grid = np.asarray(data, dtype=np.int8).reshape(height, width)
    rows, columns = np.nonzero(grid >= LETHAL)
    return np.column_stack((origin_x + (columns + 0.5) * resolution, origin_y + (rows + 0.5) * resolution))


def low_obstacle_clearance(points, xy, yaw, direction, radius=BODY_RADIUS_M):
    """Metres the robot can drive straight in `direction` (REVERSE or FORWARD) before its body, a circle of
    `radius`, reaches one of `points`. NO_RETURN_M when nothing lies in the way.

    Points behind the direction of travel are ignored, so a robot touching an obstacle may drive away from it.
    """
    if len(points) == 0:
        return NO_RETURN_M
    offsets = np.asarray(points, dtype=float) - np.asarray(xy, dtype=float)
    along = direction * (offsets[:, 0] * math.cos(yaw) + offsets[:, 1] * math.sin(yaw))
    across = offsets[:, 1] * math.cos(yaw) - offsets[:, 0] * math.sin(yaw)
    in_way = (along > 0.0) & (np.abs(across) < radius)
    if not in_way.any():
        return NO_RETURN_M
    free = along[in_way] - np.sqrt(radius**2 - across[in_way] ** 2)
    return float(np.clip(free.min(), a_min=0.0, a_max=NO_RETURN_M))


def arc_minima(ranges, angle_min, angle_increment, mount_yaw):
    """Closest (rear, front, side) lidar return in the robot frame. `mount_yaw` is the lidar's yaw on the
    robot, in radians; an arc without a return gives NO_RETURN_M."""
    rear, front, side = NO_RETURN_M, NO_RETURN_M, NO_RETURN_M
    for index, distance in enumerate(ranges):
        if not (math.isfinite(distance) and distance > 0.05):
            continue
        angle = angle_min + index * angle_increment + mount_yaw
        off = math.degrees(abs(math.remainder(angle, 2 * math.pi)))
        if off >= REAR_ARC_DEG:
            rear = min(rear, distance)
        elif off <= FRONT_ARC_DEG:
            front = min(front, distance)
        else:
            side = min(side, distance)
    return rear, front, side


def side_closing(start_min, now_min, stop_range=SIDE_STOP_M, margin=SIDE_CLOSING_M):
    """True when the robot is moving into something beside it. A robot that merely starts next to a wall and
    does not get nearer may still leave."""
    return now_min < stop_range and now_min < start_min - margin


def lidar_progress(start_ranges, now_ranges, angle_min, angle_increment, mount_yaw, direction):
    """Metres the lidar shows the robot has moved straight in `direction` (REVERSE or FORWARD) between two scans:
    the median change along the driving axis. None when too few beams have a return in both scans."""
    changes = []
    for index, (before, after) in enumerate(zip(start_ranges, now_ranges)):
        if not all(math.isfinite(value) and value > 0.05 for value in (before, after)):
            continue
        angle = math.remainder(angle_min + index * angle_increment + mount_yaw, 2 * math.pi)
        off = math.degrees(abs(angle))
        if off <= AXIS_ARC_DEG:
            ahead = 1.0
        elif off >= 180.0 - AXIS_ARC_DEG:
            ahead = -1.0
        else:
            continue
        # Driving forward shortens the beams ahead and lengthens those behind.
        changes.append(direction * ahead * (before - after))
    if len(changes) < MIN_AXIS_BEAMS:
        return None
    changes.sort()
    middle = len(changes) // 2
    return (changes[middle] + changes[~middle]) / 2.0


def wheels_slipping(odom_moved, progress):
    """True when odometry says the robot has driven and the lidar says it mostly has not. False when unsure."""
    if odom_moved < SLIP_CHECK_M or progress is None:
        return False
    return progress < SLIP_SHARE * odom_moved
