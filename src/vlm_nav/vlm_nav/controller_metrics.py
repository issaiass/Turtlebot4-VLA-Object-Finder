"""Measures for the comparison of local controllers (plan 32-C.3, docs/controller_comparison.md). No ROS imports.

One drive gives a path the planner made, the true positions of the robot while it drove (10 Hz), the robot's speeds from
its odometry and the closest lidar return of each scan. From those:

- tracking error: how far the robot was from the planned path (distance to the nearest point of the path, metres);
- smoothness: the root mean square of the linear and angular acceleration and of the linear jerk, taken from the
  speeds, and how often the turning direction reversed (a robot that zigzags reverses it often);
- clearance: the smallest lidar range of the drive. The lidar is on the robot, so this is the distance from the sensor
  to the nearest thing, wall or person, not from the edge of the robot.
"""
import math

TURN_DEADBAND_RPS = 0.05  # turning slower than this is not a turn: noise around zero does not count as a reversal


def _point_to_segment(p, a, b):
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    length2 = dx * dx + dy * dy
    along = 0.0 if length2 == 0 else ((p[0] - ax) * dx + (p[1] - ay) * dy) / length2
    t = 0.0 if along < 0 else (1.0 if along > 1 else along)  # beyond an end of the segment, the end is nearest
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


def distance_to_path(point, path):
    """Distance from `point` to the polyline `path` (a list of (x, y)); None for an empty path."""
    if not path:
        return None
    if len(path) == 1:
        return math.dist(point, path[0])
    return min(_point_to_segment(point, a, b) for a, b in zip(path, path[1:]))


def tracking_error(path, positions):
    """Mean, 95th percentile and largest distance (m) of the true positions from the planned path."""
    errors = [d for d in (distance_to_path(p, path) for p in positions) if d is not None]
    return spread(errors)


def spread(values):
    """Mean, 95th percentile, largest and number of `values`; None when there are none."""
    if not values:
        return None
    ordered = sorted(values)
    return {"mean": sum(ordered) / len(ordered), "p95": ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))],
            "max": ordered[-1], "n": len(ordered)}


def _rms(values):
    return math.sqrt(sum(v * v for v in values) / len(values)) if values else None


def _slopes(times, values):
    """Finite differences of `values` over `times`; steps with no time between them are skipped."""
    return [(v1 - v0) / (t1 - t0) for (t0, v0), (t1, v1) in zip(zip(times, values), zip(times[1:], values[1:]))
            if t1 > t0]


def smoothness(times, linear, angular):
    """RMS acceleration (m/s^2, rad/s^2), RMS linear jerk (m/s^3) and the number of turn reversals of one drive.

    `times` in seconds, `linear` and `angular` the speeds at those times. Fewer than three samples give None."""
    if len(times) < 3 or not len(times) == len(linear) == len(angular):
        return None
    accel = _slopes(times, linear)
    return {
        "linear_accel_rms": _rms(accel),
        "angular_accel_rms": _rms(_slopes(times, angular)),
        "linear_jerk_rms": _rms(_slopes(times[1:], accel)),
        "turn_reversals": turn_reversals(angular),
    }


def turn_reversals(angular):
    """How many times the turning direction changed sign, ignoring turning slower than TURN_DEADBAND_RPS."""
    signs = [1 if w > 0 else -1 for w in angular if abs(w) > TURN_DEADBAND_RPS]
    return sum(1 for a, b in zip(signs, signs[1:]) if a != b)


def clearance(ranges):
    """The smallest lidar range (m) of a drive; None when no scan was read."""
    finite = [r for r in ranges if r is not None and math.isfinite(r) and r > 0]
    return min(finite) if finite else None


def _mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def summarize(trials):
    """Pool the drives of one controller in one scenario: `{"drives", "succeeded", "within_tolerance", ...}`.

    A drive that did not run (`invalid`) is counted and left out of the rest. Times are taken over the drives that
    succeeded: a drive that gave up early is not a fast one."""
    ran = [t for t in trials if "invalid" not in t]
    won = [t for t in ran if t["succeeded"]]
    return {
        "drives": len(ran), "invalid": len(trials) - len(ran),
        "succeeded": len(won), "within_tolerance": sum(1 for t in ran if t["within_tolerance"]),
        "seconds_mean": _mean(t["seconds"] for t in won),
        "tracking_mean_m": _mean((t["tracking"] or {}).get("mean") for t in ran),
        "tracking_max_m": max((t["tracking"]["max"] for t in ran if t["tracking"]), default=None),
        "accel_rms": _mean((t["smoothness"] or {}).get("linear_accel_rms") for t in ran),
        "turn_accel_rms": _mean((t["smoothness"] or {}).get("angular_accel_rms") for t in ran),
        "jerk_rms": _mean((t["smoothness"] or {}).get("linear_jerk_rms") for t in ran),
        "reversals_mean": _mean((t["smoothness"] or {}).get("turn_reversals") for t in ran),
        "clearance_min_m": min((t["clearance_m"] for t in ran if t["clearance_m"] is not None), default=None),
        "clearance_mean_m": _mean(t["clearance_m"] for t in ran),
    }


def _cell(value, digits):
    return "-" if value is None else f"{value:.{digits}f}"


def table(by_controller):
    """Markdown for `{controller: summary}` of one scenario, in the order given."""
    rows = [
        ("Drives (not run)", lambda s: f"{s['drives']} ({s['invalid']})"),
        ("Nav2 reported success", lambda s: f"{s['succeeded']} of {s['drives']}"),
        ("Robot within 0.25 m of the goal", lambda s: f"{s['within_tolerance']} of {s['drives']}"),
        ("Time, mean of the successes (s)", lambda s: _cell(s["seconds_mean"], digits=1)),
        ("Distance from the planned path, mean / worst (m)",
         lambda s: f"{_cell(s['tracking_mean_m'], digits=3)} / {_cell(s['tracking_max_m'], digits=3)}"),
        ("Linear acceleration, RMS (m/s^2)", lambda s: _cell(s["accel_rms"], digits=3)),
        ("Turning acceleration, RMS (rad/s^2)", lambda s: _cell(s["turn_accel_rms"], digits=3)),
        ("Linear jerk, RMS (m/s^3)", lambda s: _cell(s["jerk_rms"], digits=2)),
        ("Turn reversals per drive", lambda s: _cell(s["reversals_mean"], digits=1)),
        ("Closest lidar return, smallest / mean (m)",
         lambda s: f"{_cell(s['clearance_min_m'], digits=2)} / {_cell(s['clearance_mean_m'], digits=2)}"),
    ]
    names = list(by_controller)
    lines = ["| | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    lines += [f"| {label} | " + " | ".join(cell(by_controller[n]) for n in names) + " |" for label, cell in rows]
    return "\n".join(lines)
