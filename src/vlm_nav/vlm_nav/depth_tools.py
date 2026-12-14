"""Depth as agent tools (plan 10.4): numpy functions on a depth image in metres; no ROS imports.

- `distance_ahead`: how far the nearest thing straight ahead is, above the floor line of the image.
- `clearance_ahead`: whether the strip the robot would sweep going straight ahead is free, in the base frame.
- `nearest_objects`: the 3D objects of plan 10.2, nearest to the robot first, with distance and bearing.
- `size_plausible`: a sighting whose measured size cannot be the thing named is refused before it is stored as found.
- `occluder_side` and `far_side_first`: when a nearer surface hides part of a candidate, which way to step to see it.
The simulated depth is exact (docs/depth_accuracy.md); on a real camera these numbers carry its noise (plan 10.5).
"""
import math

import numpy as np

STRIP_HALF_WIDTH_PX = 20  # distance ahead: the middle of the image, this far to either side of the centre column
STRIP_ROWS_ABOVE_PX = 40  # and this many rows above the centre row (above the floor line at any range)
NEAR_PERCENTILE = 10  # the nearest tenth: one stray pixel does not decide, a thin pole still shows
MIN_VALID_PIXELS = 12
MIN_RANGE_M = 0.15  # as perception.project_box
MAX_RANGE_M = 8.0  # as perception.project_box and the costmap's obstacle_max_range
SWEEP_HALF_WIDTH_M = 0.38  # the robot's radius in nav2.yaml (0.33) and 5 cm
SWEEP_ABOVE_FLOOR_M = (0.08, 1.2)  # in the base frame: below the lower bound is floor (and its tilt), above the robot
SWEEP_MIN_POINTS = 6  # fewer points inside the strip than this are noise, not an obstacle
MAX_CLEARANCE_QUERY_M = 3.0
MAP_LIST_LIMIT = 5

# Plausible size of the box on the object in metres: (width low, high, height low, high). The box is the 2D box
# scaled by depth (docs/objects3d.md), so a turned object shows its diagonal: the bounds are wide on purpose. Chosen
# from the objects of the simulated warehouse and ordinary sizes, not measured on many sightings; unknown words pass.
SIZE_BOUNDS = {
    "chair": (0.2, 1.3, 0.3, 1.7),
    "barrel": (0.25, 1.1, 0.3, 1.5),
    "box": (0.15, 1.6, 0.1, 1.6),
    "crate": (0.2, 1.8, 0.15, 1.6),
    "cone": (0.1, 0.8, 0.2, 1.1),
}


def _not_below_zero(index):
    return index if index > 0 else 0


def distance_ahead(depth):
    """Metres to the nearest thing straight ahead, or None when the strip has no valid depth. Uses the strip above the
    centre row, so the floor in front of the robot is not "something ahead"."""
    h, w = depth.shape
    strip = depth[_not_below_zero(h // 2 - STRIP_ROWS_ABOVE_PX):h // 2 + 1,
                  _not_below_zero(w // 2 - STRIP_HALF_WIDTH_PX):w // 2 + STRIP_HALF_WIDTH_PX + 1]
    good = strip[np.isfinite(strip) & (strip > MIN_RANGE_M) & (strip < MAX_RANGE_M)]
    if good.size < MIN_VALID_PIXELS:
        return None
    return float(np.percentile(good, q=NEAR_PERCENTILE))


def clearance_ahead(depth, intrinsic, base_to_camera, length_m):
    """Is the strip `length_m` ahead of the base, as wide as the robot, free? Returns (clear, nearest_m): `nearest_m` is
    the forward distance of the nearest point in the strip (None when clear). Points are the depth image in the base
    frame; those from SWEEP_ABOVE_FLOOR_M above the floor count. A strip that the camera cannot see (nothing
    valid) is not called clear: returns (None, None)."""
    fx, fy, cx, cy = intrinsic
    rows, cols = np.mgrid[0:depth.shape[0], 0:depth.shape[1]]
    usable = np.isfinite(depth) & (depth > MIN_RANGE_M) & (depth < MAX_RANGE_M)
    if int(usable.sum()) < MIN_VALID_PIXELS:
        return None, None
    z = depth[usable]
    camera = np.stack([(cols[usable] - cx) / fx * z, (rows[usable] - cy) / fy * z, z, np.ones(z.size)])
    base = (np.asarray(base_to_camera) @ camera)[:3]
    low, high = SWEEP_ABOVE_FLOOR_M
    inside = ((base[0] > 0.0) & (base[0] <= length_m) & (np.abs(base[1]) <= SWEEP_HALF_WIDTH_M)
              & (base[2] >= low) & (base[2] <= high))
    if int(inside.sum()) < SWEEP_MIN_POINTS:
        return True, None
    return False, float(np.percentile(base[0][inside], q=NEAR_PERCENTILE))


def nearest_objects(objects, pose, label=None, limit=MAP_LIST_LIMIT):
    """The 3D objects (dictionaries of objects3d.Object3D), nearest first, each with `distance_m` from the robot at
    `pose` = (x, y) and `bearing_deg` (map frame, counter-clockwise from +x)."""
    listed = []
    for item in objects:
        if label is not None and item["label"] != label:
            continue
        dx, dy = item["x"] - pose[0], item["y"] - pose[1]
        listed.append({**item, "distance_m": math.hypot(dx, dy), "bearing_deg": math.degrees(math.atan2(dy, dx))})
    return sorted(listed, key=lambda item: item["distance_m"])[:limit]


def size_plausible(label, width_m, height_m):
    """False when the measured box is outside the sizes of what the label names (a chair 4 m wide is a wall or a
    poster). True for words that have no bounds, and when the size is missing."""
    if width_m is None or height_m is None:
        return True
    for word, (w_low, w_high, h_low, h_high) in SIZE_BOUNDS.items():
        if word in label.lower().split():
            return w_low <= width_m <= w_high and h_low <= height_m <= h_high
    return True


def occluder_side(box, depth, gap_m=0.6, min_offset=0.15):
    """Which side of the box a nearer surface covers: -1 left, +1 right, 0 when it is not one-sided. The nearer
    surface is what lies within `gap_m` of the nearest fifth of the valid depth in the box (as
    perception.project_box)."""
    x1, y1, x2, y2 = (int(round(v)) for v in box)
    roi = depth[_not_below_zero(y1):y2, _not_below_zero(x1):x2]
    valid = np.isfinite(roi) & (roi > MIN_RANGE_M) & (roi < MAX_RANGE_M)
    if int(valid.sum()) < MIN_VALID_PIXELS:
        return 0
    near = float(np.percentile(roi[valid], q=20))
    nearer = valid & (roi <= near + gap_m)
    if nearer.all() or not nearer.any():
        return 0
    columns = np.nonzero(nearer)[1]
    offset = (float(columns.mean()) - (roi.shape[1] - 1) / 2.0) / roi.shape[1]
    return 0 if abs(offset) < min_offset else (1 if offset > 0 else -1)


def far_side_first(points, robot_xy, spot, occluder):
    """Order candidate viewpoints (x, y, heading) so the one on the side away from the occluder comes first: stepping
    away from the nearer surface moves it off the object (parallax). With no known side the order is kept."""
    if occluder == 0:
        return list(points)

    def lateral(point):
        # positive: the point is on the left of the robot's line to the spot (the image's left)
        return ((spot[0] - robot_xy[0]) * (point[1] - robot_xy[1])
                - (spot[1] - robot_xy[1]) * (point[0] - robot_xy[0]))

    return sorted(points, key=lambda point: -occluder * lateral(point))
