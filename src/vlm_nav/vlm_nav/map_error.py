"""How far the walls of a SLAM map are from the walls of a reference map (plan task 37-A.3). No ROS import.

The SLAM map has its own frame. It is first placed with the transform from the recorded poses, then refined by matching
wall cells to their nearest wall cell of the reference (iterative closest point, rigid, no scale). Cells with no
reference wall within MATCH_M are counted apart: they are places the reference does not have, or a badly placed map.
"""
import math
from pathlib import Path

import numpy as np
import yaml

from vlm_nav.trajectory_error import fit_transform

MATCH_M = 0.5
NEAR_M = 0.1
OCCUPIED = 65  # of 100, as map_server's occupied_thresh 0.65


def grid_points(grid):
    """Centres of the occupied cells of an OccupancyGrid {"width", "height", "resolution", "origin", "data"}."""
    cells = np.asarray(grid["data"]).reshape(grid["height"], grid["width"])
    rows, cols = np.nonzero(cells >= OCCUPIED)
    return np.column_stack((cols + 0.5, rows + 0.5)) * grid["resolution"] + np.asarray(grid["origin"])


def map_file_points(yaml_path):
    """Centres of the occupied cells of a map_server map (binary PGM, first image row at the top, negate 0)."""
    info = yaml.safe_load(Path(yaml_path).read_text(encoding="utf-8"))
    raw = (Path(yaml_path).parent / info["image"]).read_bytes()
    tokens, at = [], 0
    while len(tokens) < 4:  # P5, width, height, maximum; comments start with #
        end = raw.index(b"\n", at)
        tokens.extend(raw[at:end].split(b"#")[0].split())
        at = end + 1
    width, height = int(tokens[1]), int(tokens[2])
    image = np.frombuffer(raw, dtype=np.uint8, offset=at, count=width * height).reshape(height, width)
    rows, cols = np.nonzero((255 - image.astype(float)) / 255 > info["occupied_thresh"])
    cells = np.column_stack((cols + 0.5, height - rows - 0.5))
    return cells * info["resolution"] + np.asarray(info["origin"][:2], dtype=float)


def nearest(points, reference, chunk=500):
    """For each point, the distance to the nearest reference point and its index."""
    distance, index = np.empty(len(points)), np.empty(len(points), dtype=int)
    centre = reference.mean(axis=0)  # near the origin the squared terms stay small and exact
    points, reference = points - centre, reference - centre
    norms = (reference ** 2).sum(axis=1)
    for first in np.arange(len(points), step=chunk):
        part = points[first:first + chunk]
        squared = (part ** 2).sum(axis=1)[:, None] + norms - 2.0 * part @ reference.T
        best = squared.argmin(axis=1)
        index[first:first + chunk] = best
        distance[first:first + chunk] = np.sqrt(((part - reference[best]) ** 2).sum(axis=1))
    return distance, index


def place(points, transform):
    """Points moved by a function that maps poses (x, y, yaw)."""
    origin = np.asarray(transform((0.0, 0.0, 0.0))[:2])
    x_axis = np.asarray(transform((1.0, 0.0, 0.0))[:2]) - origin
    y_axis = np.asarray(transform((0.0, 1.0, 0.0))[:2]) - origin
    return origin + points[:, :1] * x_axis + points[:, 1:] * y_axis


def normals(reference, neighbours=8, chunk=500):
    """For each reference point, the unit normal of the wall through it: the direction its neighbours spread least."""
    centred = reference - reference.mean(axis=0)
    norms = (centred ** 2).sum(axis=1)
    out = np.empty_like(centred)
    for first in np.arange(len(centred), step=chunk):
        part = centred[first:first + chunk]
        squared = (part ** 2).sum(axis=1)[:, None] + norms - 2.0 * part @ centred.T
        count = min(neighbours, len(centred))
        near = centred[np.argpartition(squared, kth=count - 1, axis=1)[:, :count]]
        near = near - near.mean(axis=1, keepdims=True)
        _values, vectors = np.linalg.eigh(np.einsum("nki,nkj->nij", near, near))
        out[first:first + chunk] = vectors[:, :, 0]
    return out


def refine(points, reference, iterations=50):
    """The points after iterative closest point, point to wall line: a point may slide along its wall, so evenly
    spaced cells do not hold it half a cell away."""
    lines = normals(reference)
    for _ in range(iterations):
        distance, index = nearest(points, reference)
        close = distance <= MATCH_M
        if close.sum() < 10:
            break
        moving, normal = points[close], lines[index[close]]
        centre = moving.mean(axis=0)
        arm = moving - centre
        jacobian = np.column_stack((normal, normal[:, 1] * arm[:, 0] - normal[:, 0] * arm[:, 1]))
        residual = (normal * (moving - reference[index[close]])).sum(axis=1)
        step = np.linalg.lstsq(jacobian, -residual, rcond=None)[0]
        cos, sin = math.cos(step[2]), math.sin(step[2])
        points = (points - centre) @ np.array([[cos, sin], [-sin, cos]]) + centre + step[:2]
        if np.abs(step).max() < 1e-5:
            break
    return points


def map_error(grid, reference, rows):
    """{"cells", "matched_share", "near_share", "median_m", "p95_m"} of one run. `rows` hold "slam" and "amcl" poses:
    AMCL gives the pose in the reference frame for the first placing."""
    both = [r for r in rows if r.get("slam") and r.get("amcl")]
    start = fit_transform([r["amcl"] for r in both], [r["slam"] for r in both])
    points = refine(place(grid_points(grid), start), reference)
    distance, _ = nearest(points, reference)
    matched = distance[distance <= MATCH_M]
    if not len(matched):
        return {"cells": len(points), "matched_share": 0.0, "near_share": 0.0, "median_m": math.nan, "p95_m": math.nan}
    return {
        "cells": len(points),
        "matched_share": len(matched) / len(points),
        "near_share": float((distance <= NEAR_M).mean()),
        "median_m": float(np.median(matched)),
        "p95_m": float(np.percentile(matched, q=95)),
    }
