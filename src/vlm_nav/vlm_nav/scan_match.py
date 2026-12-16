"""Does the lidar scan fit the map at the pose AMCL claims? (docs/scan_map_check.md). No ROS import.

The other localization rules compare AMCL with the wheel odometry, and a robot that is picked up and put down changes
neither (docs/kidnapped_robot.md). This compares AMCL with what the lidar sees: the share of beam endpoints that land
on or next to an occupied cell of the map when the scan is drawn at the claimed pose.
"""
import math

import numpy as np

OCCUPIED = 65  # map cells at or above this are walls, as in Nav2's occupied threshold
TOLERANCE_M = 0.2  # a beam endpoint this close to a wall counts as explained by the map
MIN_BEAMS = 60  # fewer usable beams than this say nothing either way


class MapMatcher:
    def __init__(self, data, width, height, resolution, origin_x, origin_y, tolerance=TOLERANCE_M):
        walls = np.asarray(data, dtype=np.int16).reshape((height, width)) >= OCCUPIED
        reach = int(round(tolerance / resolution))
        padded = np.pad(walls, pad_width=reach)
        near = np.zeros_like(walls)
        for dy in range(-reach, reach + 1):
            for dx in range(-reach, reach + 1):
                if dx * dx + dy * dy <= reach * reach:
                    near |= padded[reach + dy:reach + dy + height, reach + dx:reach + dx + width]
        self._near = near
        self._resolution, self._origin = resolution, (origin_x, origin_y)

    def score(self, pose, mount, ranges, angle_min, angle_increment, range_min, range_max):
        """Share of usable beams explained by the map, or None with too few beams to judge.

        pose: (x, y, yaw) of the robot in the map. mount: (x, y, yaw) of the lidar on the robot."""
        r = np.asarray(ranges, dtype=float)
        usable = np.isfinite(r) & (r > range_min) & (r < range_max)
        if int(usable.sum()) < MIN_BEAMS:
            return None
        c, s = math.cos(pose[2]), math.sin(pose[2])
        lx, ly = pose[0] + c * mount[0] - s * mount[1], pose[1] + s * mount[0] + c * mount[1]
        angle = pose[2] + mount[2] + angle_min + angle_increment * np.flatnonzero(usable)
        col = np.floor((lx + r[usable] * np.cos(angle) - self._origin[0]) / self._resolution).astype(int)
        row = np.floor((ly + r[usable] * np.sin(angle) - self._origin[1]) / self._resolution).astype(int)
        height, width = self._near.shape
        inside = (col >= 0) & (col < width) & (row >= 0) & (row < height)
        return float(self._near[row[inside], col[inside]].sum() / usable.sum())
