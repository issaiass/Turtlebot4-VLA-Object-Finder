"""Did the robot arrive at a stop? (plan 31-RP.2). Pure logic, no ROS imports.

Nav2 reports success when its controller says the goal is reached. The mission checks the robot's own pose too,
because the two can disagree (found on 2026-12-10: a stop was marked done 1.1 m short).
"""

import math

ARRIVAL_TOLERANCE_M = 0.5  # looser than Nav2's goal tolerance (0.25 m), to allow for localisation error


def distance(stop_xy, robot_xy):
    return math.dist((float(stop_xy[0]), float(stop_xy[1])), (float(robot_xy[0]), float(robot_xy[1])))


def arrived(stop_xy, robot_xy, tolerance=ARRIVAL_TOLERANCE_M):
    """True when the robot's pose is within `tolerance` metres of the stop."""
    return distance(stop_xy, robot_xy) <= tolerance


ARRIVAL_SERVICE = "/vlm_nav/arrival_check"  # std_srvs/Trigger, served by the gateway's RosExecutor: asks the lidar
NO_POSE = "no robot pose after the goal"


def too_far(gap):
    return f"Nav2 reported the goal reached, but the robot is {gap:.2f} m from the stop"


def verdict(stop_xy, robot_xy, ask_lidar, tolerance=ARRIVAL_TOLERANCE_M):
    """Why the drive did not arrive, or '' when it did.

    The robot's own pose is checked first: a robot that is plainly elsewhere needs no scan. `ask_lidar()` returns the
    reason the scans disagree with the map, or ''. It is only asked for a robot that is at the stop."""
    if robot_xy is None:
        return NO_POSE
    gap = distance(stop_xy, robot_xy)
    if gap > tolerance:
        return too_far(gap)
    return ask_lidar()
