import math
import random

import numpy as np
import pytest

from vlm_nav.explore import frontier_cells, next_viewpoint
from vlm_nav.plan import OccupancyView


def generated_map(seed, size=40, res=0.5):
    """Walls on the border and a few random blocks; the north-east quarter is unknown."""
    rng = np.random.default_rng(seed)
    grid = np.zeros((size, size), dtype=np.int16)
    grid[0, :] = grid[-1, :] = grid[:, 0] = grid[:, -1] = 100
    for _ in range(4):
        r, c = rng.integers(5, size - 8, 2)
        grid[r : r + 4, c : c + 4] = 100
    grid[size // 2 :, size // 2 :] = -1
    return OccupancyView(grid.ravel(), size, size, res, 0.0, 0.0)


def test_frontiers_are_free_cells_next_to_unknown():
    view = generated_map(1)
    frontiers = frontier_cells(view)
    assert frontiers
    for row, col in frontiers:
        assert view.grid[row, col] == 0
        neighbours = [
            view.grid[row + dr, col + dc]
            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1))
            if 0 <= row + dr < view.grid.shape[0] and 0 <= col + dc < view.grid.shape[1]
        ]
        assert -1 in neighbours


def test_no_frontier_means_no_viewpoint():
    grid = np.zeros((10, 10), dtype=np.int16)
    view = OccupancyView(grid.ravel(), 10, 10, 0.5, 0.0, 0.0)
    assert next_viewpoint(view, (2.0, 2.0), [], "greedy", random.Random(0)) is None


def test_greedy_picks_the_nearest_frontier():
    from vlm_nav.explore import cell_centre
    from vlm_nav.explore import frontier_cells as cells

    view = generated_map(2)
    pose = (1.0, 1.0)
    chosen = next_viewpoint(view, pose, [], "greedy", random.Random(0))
    centres = [
        cell_centre(view, r, c) for r, c in cells(view) if view.clearance(*cell_centre(view, r, c), 0.45) >= 0.45
    ]
    nearest = min(centres, key=lambda p: np.hypot(p[0] - pose[0], p[1] - pose[1]))
    assert chosen == nearest


def run_until_exhausted(view, strategy, seed, limit=400):
    rng = random.Random(seed)
    pose, visited = (1.0, 1.0), []
    while len(visited) < limit:
        target = next_viewpoint(view, pose, visited, strategy, rng)
        if target is None:
            return len(visited)
        visited.append(target)
        pose = target
    return len(visited)


@pytest.mark.parametrize("seed", range(10))
def test_both_strategies_cover_every_frontier_on_ten_maps(seed):
    view = generated_map(seed)
    greedy = run_until_exhausted(view, "greedy", seed)
    random_steps = run_until_exhausted(view, "random", seed)
    assert greedy < 400 and random_steps < 400
    assert greedy <= random_steps * 2 + 5  # greedy should not need far more viewpoints than random


def test_known_map_is_covered_by_coverage_points_until_exhausted():
    from vlm_nav.explore import search_viewpoint

    grid = np.zeros((40, 40), dtype=np.int16)
    grid[0, :] = grid[-1, :] = grid[:, 0] = grid[:, -1] = 100
    view = OccupancyView(grid.ravel(), 40, 40, 0.5, 0.0, 0.0)
    rng = random.Random(0)
    pose, visited = (2.0, 2.0), []
    while len(visited) < 100:
        target = search_viewpoint(view, pose, visited, "greedy", rng)
        if target is None:
            break
        visited.append(target)
        pose = target
    assert 3 <= len(visited) < 100  # covers the floor with a few points, then stops
    assert search_viewpoint(view, pose, visited, "greedy", rng) is None


def test_sweep_starts_at_the_lane_nearest_the_robot_and_alternates():
    from vlm_nav.explore import sweep_order

    points = [(x, y) for y in (0.0, 3.0, 6.0) for x in (0.0, 3.0)]
    order = sweep_order(points, pose=(0.0, 3.0), spacing=3.0)
    assert {round(p[1]) for p in order[:2]} == {3}  # first lane is the one the robot is in
    assert order[0][0] < order[1][0]  # first lane left to right
    assert order[2][0] > order[3][0]  # next lane right to left
    assert len(order) == len(points)


def test_frontiers_closer_than_the_minimum_distance_are_not_targets():
    import numpy as np
    from vlm_nav.explore import next_viewpoint
    from vlm_nav.plan import OccupancyView

    grid = np.full((40, 40), fill_value=-1, dtype=np.int16)  # unknown
    grid[10:30, 10:30] = 0  # a known free square, with unknown space around it
    view = OccupancyView(grid.ravel(), 40, 40, 0.1, 0.0, 0.0)
    pose = (1.5, 1.5)  # the robot stands at the corner of the known square
    near = next_viewpoint(view, pose, [], "greedy", random.Random(0), clearance=0.0, min_distance=0.0)
    far = next_viewpoint(view, pose, [], "greedy", random.Random(0), clearance=0.0, min_distance=1.5)
    assert near is not None and math.hypot(near[0] - pose[0], near[1] - pose[1]) < 1.5
    assert far is not None and math.hypot(far[0] - pose[0], far[1] - pose[1]) >= 1.5
