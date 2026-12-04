"""Exploration of unknown space (epic 5): frontier cells, greedy and random choice.

A frontier is a known free cell with an unknown neighbour: the edge of what the robot has seen.
Greedy visits the nearest unvisited frontier; random picks one at random. Both respect the
clearance from walls, so a viewpoint is never chosen where the robot would be too close to a wall.
Pure functions over plan.OccupancyView: no ROS, tested on generated maps.
"""

import math

import cv2
import numpy as np

from vlm_nav.plan import OCCUPIED_THRESHOLD, UNKNOWN

NEIGHBOURS = ((1, 0), (-1, 0), (0, 1), (0, -1))
START_REACH_M = 0.75  # a robot standing closer to something than the clearance searches from a clear cell this near


def frontier_cells(view):
    """(row, col) of free cells that touch unknown space."""
    grid = view.grid
    free = (grid >= 0) & (grid < OCCUPIED_THRESHOLD)
    unknown = grid == UNKNOWN
    touches = np.zeros_like(free)
    for dr, dc in NEIGHBOURS:
        shifted = np.zeros_like(unknown)
        rows = slice(max(0, -dr), grid.shape[0] - max(0, dr))
        cols = slice(max(0, -dc), grid.shape[1] - max(0, dc))
        src_rows = slice(max(0, dr), grid.shape[0] - max(0, -dr))
        src_cols = slice(max(0, dc), grid.shape[1] - max(0, -dc))
        shifted[rows, cols] = unknown[src_rows, src_cols]
        touches |= shifted
    rows, cols = np.nonzero(free & touches)
    return list(zip(rows.tolist(), cols.tolist()))


def cell_centre(view, row, col):
    """World position (x, y) of the centre of a map cell."""
    return (view.origin_x + (col + 0.5) * view.resolution, view.origin_y + (row + 0.5) * view.resolution)


def next_viewpoint(view, pose, visited, strategy, rng, clearance=0.45, min_gap=1.0, min_distance=0.0):
    """Return the next (x, y) to visit, or None when no frontier is left.

    visited: list of (x, y) already visited. A candidate closer than min_gap to a visited point is skipped.
    min_distance: a candidate closer than this to the robot is skipped (a move there covers no new ground).
    """
    candidates = []
    for row, col in frontier_cells(view):
        x, y = cell_centre(view, row, col)
        if view.clearance(x, y, clearance) < clearance:
            continue
        if math.hypot(x - pose[0], y - pose[1]) < min_distance:
            continue
        if any(math.hypot(x - vx, y - vy) < min_gap for vx, vy in visited):
            continue
        candidates.append((x, y))
    if not candidates:
        return None
    if strategy == "random":
        return rng.choice(candidates)
    return min(candidates, key=lambda p: math.hypot(p[0] - pose[0], p[1] - pose[1]))


def sweep_order(points, pose, spacing=3.0):
    """Lanes (boustrophedon) starting from the lane nearest the robot, then outward, alternating direction.

    The sweep covers the floor on a predictable schedule and never leaves the nearby lanes to the end.
    """
    lanes = {}
    for x, y in points:
        lanes.setdefault(round(y / spacing), []).append((x, y))
    start = round(pose[1] / spacing)
    order = sorted(lanes, key=lambda lane: (abs(lane - start), lane))
    ordered = []
    for index, lane in enumerate(order):
        ordered.extend(sorted(lanes[lane], key=lambda p: p[0], reverse=bool(index % 2)))
    return ordered


def clear_start(view, pose, clearance, reach=START_REACH_M):
    """`pose` when it keeps the clearance; otherwise the nearest known free place within `reach` that does and
    that a straight line over free cells leads to. None when there is none.

    Without this a robot that ended a failed drive close to something found no viewpoint at all and gave up.
    """
    free = np.pad(array=(view.grid == 0).astype(np.uint8), pad_width=1)
    distance = cv2.distanceTransform(src=free, distanceType=cv2.DIST_L2, maskSize=5)[1:-1, 1:-1] * view.resolution
    safe = distance >= clearance
    row, col = view.cell(pose[0], pose[1])
    if not view.in_bounds(row, col):
        return None
    if safe[row, col]:
        return (pose[0], pose[1])
    rows, cols = np.nonzero(safe)
    distance = np.hypot(rows - row, cols - col) * view.resolution
    for index in np.argsort(distance):
        if distance[index] > reach:
            break
        if _open_line(view, (row, col), (rows[index], cols[index])):
            return cell_centre(view, int(rows[index]), int(cols[index]))
    return None


def _open_line(view, start, end):
    """True when the cells on the straight line after `start` up to `end` are all known free."""
    steps = int(max(abs(end[0] - start[0]), abs(end[1] - start[1])))
    for step in range(steps):
        share = (step + 1) / steps
        row = round(start[0] + (end[0] - start[0]) * share)
        col = round(start[1] + (end[1] - start[1]) * share)
        if not 0 <= view.grid[row, col] < OCCUPIED_THRESHOLD:
            return False
    return True


def coverage_viewpoint(view, pose, visited, clearance=0.45, spacing=3.0, min_gap=1.0):
    """For a fully known map: the next clearance-safe, reachable point in lane order that is not yet visited.

    Uses the navigator's search.viewpoints for the reachable free floor, then sweeps it in lanes.
    """
    from vlm_nav.search import viewpoints

    start = clear_start(view=view, pose=pose, clearance=clearance)
    if start is None:
        return None
    candidates = viewpoints(
        view.grid,
        view.resolution,
        (view.origin_x, view.origin_y, 0.0),
        start,
        spacing=spacing,
        clearance=clearance,
        limit=400,
    )
    for x, y in sweep_order(candidates, pose, spacing):
        if all(math.hypot(x - vx, y - vy) >= min_gap for vx, vy in visited):
            return (x, y)
    return None


def search_viewpoint(view, pose, visited, strategy, rng, clearance=0.45, min_distance=0.0):
    """Frontiers first (unknown space); when none are left, coverage of the known free floor."""
    target = next_viewpoint(view, pose, visited, strategy, rng, clearance=clearance, min_distance=min_distance)
    if target is not None:
        return target
    return coverage_viewpoint(view, pose, visited, clearance=clearance)
