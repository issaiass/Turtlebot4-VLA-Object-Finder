"""37-A.3: wall distance between a SLAM map and a reference map (vlm_nav/map_error.py)."""
import math

import numpy as np
import pytest

from vlm_nav.map_error import grid_points, map_error, map_file_points, nearest


def approx(value, tolerance=1e-6):
    return pytest.approx(expected=value, abs=tolerance)


def room():
    """Wall points of an L-shaped room on a 0.1 m grid: no rotation of it looks the same."""
    long_wall = [(x / 10 + 0.05, 0.05) for x in np.arange(60)]
    side_wall = [(0.05, y / 10 + 0.05) for y in np.arange(start=1, stop=30)]
    stub = [(3.05, y / 10 + 0.05) for y in np.arange(start=1, stop=12)]
    return np.array(long_wall + side_wall + stub)


def grid_of(points, resolution=0.1):
    width, height = 80, 50
    data = [0] * (width * height)
    for x, y in points:
        data[int(y / resolution) * width + int(x / resolution)] = 100
    return {"width": width, "height": height, "resolution": resolution, "origin": [0.0, 0.0], "data": data}


def poses(turn, dx, dy):
    """AMCL poses in the reference frame and the same poses in a SLAM frame that is turned and shifted."""
    rows = []
    for i in range(20):
        x, y = 1.0 + 0.1 * i, 1.0 + 0.02 * i * i
        c, s = math.cos(turn), math.sin(turn)
        rows.append({"amcl": (c * x - s * y + dx, s * x + c * y + dy, turn), "slam": (x, y, 0.0)})
    return rows


def test_grid_cells_become_their_centres():
    grid = {"width": 3, "height": 2, "resolution": 0.5, "origin": [1.0, -1.0], "data": [0, 100, -1, 0, 0, 70]}
    assert grid_points(grid).tolist() == [[1.75, -0.75], [2.25, -0.25]]


def test_a_map_file_is_read_with_its_first_row_at_the_top(tmp_path):
    (tmp_path / "m.pgm").write_bytes(b"P5\n# made by hand\n3 2\n255\n" + bytes([0, 254, 254, 254, 254, 0]))
    (tmp_path / "m.yaml").write_text("image: m.pgm\nresolution: 1.0\norigin: [10, 20, 0]\noccupied_thresh: 0.65\n")
    assert sorted(map_file_points(tmp_path / "m.yaml").tolist()) == [[10.5, 21.5], [12.5, 20.5]]


def test_nearest_works_across_chunks():
    distance, index = nearest(np.array([[0.0, 0.0], [5.0, 0.0], [9.0, 0.0]]), np.array([[1.0, 0.0], [8.0, 0.0]]),
                              chunk=2)
    assert distance.tolist() == [1.0, 3.0, 1.0] and index.tolist() == [0, 1, 1]


def test_an_exact_map_in_another_frame_has_no_error_even_with_poses_that_are_a_little_off():
    walls = room()
    turn, dx, dy = 0.4, 2.0, -1.0
    c, s = math.cos(turn), math.sin(turn)
    reference = walls @ np.array([[c, s], [-s, c]]) + (dx, dy)
    result = map_error(grid_of(walls), reference, poses(turn=turn + 0.02, dx=dx + 0.1, dy=dy - 0.05))
    assert result["matched_share"] == 1.0 and result["near_share"] == 1.0
    assert result["median_m"] == approx(value=0.0, tolerance=0.005) and result["cells"] == len(walls)


def test_a_wall_the_reference_does_not_have_is_counted_apart():
    walls = room()
    extra = np.array([(x / 10 + 0.05, 4.55) for x in range(20)])
    result = map_error(grid_of(np.vstack((walls, extra))), walls, poses(turn=0.0, dx=0.0, dy=0.0))
    assert result["matched_share"] == approx(len(walls) / (len(walls) + len(extra)))
    assert result["median_m"] == approx(value=0.0, tolerance=0.005)
