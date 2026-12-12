"""Reasoning-driven route planning (plan epic 2).

The LLM proposes stops as JSON. This module parses that proposal against a strict schema,
checks every stop against the occupancy map, and checks each leg for reachability through an
injected callback (Nav2 `ComputePathToPose` in the running system). The model never decides
what is valid: this code does.
"""

import json
import math
import re
from dataclasses import dataclass

import numpy as np

from vlm_nav.reasons import (
    RejectedInput,
    PLAN_SCHEMA_INVALID,
    WAYPOINT_OUT_OF_BOUNDS,
    WAYPOINT_UNKNOWN_CELL,
    WAYPOINT_IN_KEEP_OUT,
    WAYPOINT_TOO_CLOSE_TO_WALL,
    WAYPOINT_UNREACHABLE,
)

MAX_STOPS = 12
MAX_REASON = 120
UNKNOWN = -1
OCCUPIED_THRESHOLD = 65


@dataclass(frozen=True)
class ProposedStop:
    """A stop proposed by the model, with coordinates taken from the zone table (never from the model)."""

    x: float
    y: float
    yaw: float
    reason: str


def planning_prompt(mission_text, zones, language="en"):
    """Prompt for the reasoning LLM. The answer must be one JSON object (see parse_plan)."""
    zone_list = ", ".join(zones)
    return (
        "You plan robot inspection stops in a warehouse. The mission is written in "
        f'language "{language}": {mission_text}\n'
        f"Known zones: {zone_list}.\n"
        'Return only JSON of the form {"stops":[{"zone":"<one known zone>","reason":"<short reason>"}]}. '
        f"Use at most {MAX_STOPS} stops, in visiting order. Do not invent zones. "
        "Do not output markdown."
    )


LABEL = re.compile(r"^[a-z][a-z ]{0,39}$")
MAX_LABELS_OUT = 8


def labels_prompt(mission_text):
    """Ask the model which objects the mission asks the robot to look for."""
    return (
        "List the objects the robot must look for in this mission, in English, lower case. "
        f"Mission: {mission_text}\n"
        'Return only JSON: {"labels":["<object>"]}. Use an empty list when the mission names no object. '
        "Do not output markdown."
    )


def parse_labels(text):
    """Return the validated label list, or an empty list when the answer is unusable."""
    clean = (text or "").strip()
    if clean.startswith("```"):
        clean = clean.strip("`")
        clean = clean[clean.find("{") :] if "{" in clean else clean
    try:
        data = json.loads(clean)
    except (TypeError, ValueError):
        return []
    items = data.get("labels") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    labels = []
    for item in items:
        if isinstance(item, str) and LABEL.match(item.strip().lower()):
            value = item.strip().lower()
            if value not in labels:
                labels.append(value)
    return labels[:MAX_LABELS_OUT]


def parse_plan(text, zone_poses):
    """Parse the model's answer. `zone_poses` maps each known zone name to (x, y, yaw).

    Coordinates come from the zone table, never from the model. A zone the table does not
    know is a schema error.
    """
    clean = text.strip()
    if clean.startswith("```"):
        clean = clean.strip("`")
        clean = clean[clean.find("{") :] if "{" in clean else clean
    try:
        data = json.loads(clean)
    except (TypeError, ValueError) as exc:
        raise RejectedInput(PLAN_SCHEMA_INVALID, "The plan is not valid JSON.") from exc
    stops = data.get("stops") if isinstance(data, dict) else None
    if not isinstance(stops, list) or not 1 <= len(stops) <= MAX_STOPS:
        raise RejectedInput(PLAN_SCHEMA_INVALID, f"stops must be a list of 1 to {MAX_STOPS} items.")
    proposed = []
    for item in stops:
        if not isinstance(item, dict) or set(item) - {"zone", "reason"} or "zone" not in item:
            raise RejectedInput(PLAN_SCHEMA_INVALID, 'each stop needs a "zone" and an optional "reason".')
        zone = item["zone"]
        if zone not in zone_poses:
            raise RejectedInput(PLAN_SCHEMA_INVALID, f'unknown zone "{zone}".')
        reason = str(item.get("reason", ""))[:MAX_REASON]
        x, y, yaw = zone_poses[zone]
        proposed.append(ProposedStop(float(x), float(y), float(yaw), reason))
    return proposed


class OccupancyView:
    """Read-only view of a ROS OccupancyGrid: values -1 (unknown), 0-100 (occupancy)."""

    def __init__(self, data, width, height, resolution, origin_x, origin_y):
        self.grid = np.asarray(data, dtype=np.int16).reshape(height, width)
        self.resolution = float(resolution)
        self.origin_x = float(origin_x)
        self.origin_y = float(origin_y)

    def cell(self, x, y):
        """Map cell (row, column) that contains the world point (x, y)."""
        col = math.floor((x - self.origin_x) / self.resolution)
        row = math.floor((y - self.origin_y) / self.resolution)
        return row, col

    def in_bounds(self, row, col):
        """True when the cell lies inside the map."""
        return 0 <= row < self.grid.shape[0] and 0 <= col < self.grid.shape[1]

    def drivable(self, x, y, clearance):
        """True for a mapped free place at least `clearance` metres from anything occupied."""
        row, col = self.cell(x, y)
        if not self.in_bounds(row, col):
            return False
        value = self.grid[row, col]
        return value != UNKNOWN and value < OCCUPIED_THRESHOLD and self.clearance(x, y, clearance) >= clearance

    def clearance(self, x, y, limit):
        """Distance in metres to the nearest occupied cell, searched up to `limit`."""
        row, col = self.cell(x, y)
        radius = math.ceil(limit / self.resolution)
        best = limit
        r0, r1 = max(0, row - radius), min(self.grid.shape[0], row + radius + 1)
        c0, c1 = max(0, col - radius), min(self.grid.shape[1], col + radius + 1)
        window = self.grid[r0:r1, c0:c1]
        occupied_rows, occupied_cols = np.nonzero(window >= OCCUPIED_THRESHOLD)
        for r, c in zip(occupied_rows, occupied_cols):
            d = math.hypot((r + r0 - row) * self.resolution, (c + c0 - col) * self.resolution)
            best = min(best, d)
        return best


def validate_stop(stop, view, clearance, areas=None):
    """Check one stop against the map and the no-go areas. Raises RejectedInput with a reason code."""
    if not all(math.isfinite(v) for v in (stop.x, stop.y, stop.yaw)):
        raise RejectedInput(PLAN_SCHEMA_INVALID, "stop coordinates must be finite numbers.")
    check_keepout(stop.x, stop.y, areas)
    row, col = view.cell(stop.x, stop.y)
    if not view.in_bounds(row, col):
        raise RejectedInput(WAYPOINT_OUT_OF_BOUNDS, f"stop ({stop.x:.2f}, {stop.y:.2f}) is outside the map.")
    value = view.grid[row, col]
    if value == UNKNOWN:
        raise RejectedInput(WAYPOINT_UNKNOWN_CELL, f"stop ({stop.x:.2f}, {stop.y:.2f}) is in unmapped space.")
    if value >= OCCUPIED_THRESHOLD:
        raise RejectedInput(WAYPOINT_TOO_CLOSE_TO_WALL, f"stop ({stop.x:.2f}, {stop.y:.2f}) is inside an obstacle.")
    if view.clearance(stop.x, stop.y, clearance) < clearance:
        raise RejectedInput(
            WAYPOINT_TOO_CLOSE_TO_WALL, f"stop ({stop.x:.2f}, {stop.y:.2f}) is closer than {clearance:.2f} m to a wall."
        )


def check_keepout(x, y, areas):
    """Refuse a point inside a keep-out area (areas.py)."""
    name = None if areas is None else areas.keepout_at(x, y)
    if name is not None:
        raise RejectedInput(WAYPOINT_IN_KEEP_OUT, f"({x:.2f}, {y:.2f}) is inside the keep-out area '{name}'.")


def validate_route(stops, view, clearance, start, reachable, areas=None):
    """Validate every stop, then every leg from `start`. `reachable(a, b) -> bool`.

    Returns the accepted stops in order. Raises RejectedInput for the first failure.
    """
    for stop in stops:
        validate_stop(stop, view, clearance, areas)
    previous = start
    for stop in stops:
        if not reachable(previous, stop):
            raise RejectedInput(
                WAYPOINT_UNREACHABLE, f"no path to ({stop.x:.2f}, {stop.y:.2f}) from the previous stop."
            )
        previous = stop
    return list(stops)
