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
