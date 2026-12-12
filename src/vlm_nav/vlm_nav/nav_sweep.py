"""Navigation parameter sweep (plan task 30-P.1): the spec, the per-drive numbers, the summary and the table. No ROS.

The robot-side runner (scripts/runtime/nav_sweep_probe.py) records samples and calls drive_metrics; the host script
calls summarize and render. benchmark/navigation_sweep.yaml is the spec.
"""
import math
import statistics

ENVELOPE_MAX_MPS = 0.25  # envelope.yaml: no sweep value may be faster
FACTORS = ("speed_mps", "inflation_m", "goal_tolerance_m")
SPEED_UP_S = 3.0  # the robot is still speeding up: not counted in the peak speed


class SweepError(ValueError):
    """The sweep spec is not usable."""


def load_spec(data):
    """Check the spec (a parsed YAML dict) and return it. Unknown keys and out-of-envelope values are refused."""
    expected = {"version", "baseline", "sweeps", "routes", "repeats", "drive_timeout_s"}
    if not isinstance(data, dict) or set(data) != expected:
        raise SweepError(f"the spec must have exactly {sorted(expected)}")
    baseline, sweeps = data["baseline"], data["sweeps"]
    if set(baseline) != set(FACTORS) or set(sweeps) != set(FACTORS):
        raise SweepError(f"baseline and sweeps must name exactly {list(FACTORS)}")
    for factor in FACTORS:
        values = sweeps[factor]
        if not values or len(set(values)) != len(values) or any(v <= 0 for v in values):
            raise SweepError(f"{factor}: values must be positive and different")
        if baseline[factor] not in values:
            raise SweepError(f"{factor}: the baseline {baseline[factor]} must be one of the swept values")
    if max(sweeps["speed_mps"]) > ENVELOPE_MAX_MPS:
        raise SweepError(f"speed_mps: no value may pass the envelope limit {ENVELOPE_MAX_MPS}")
    ids = [route["id"] for route in data["routes"]]
    if not ids or len(set(ids)) != len(ids):
        raise SweepError("routes need different ids")
    if not isinstance(data["repeats"], int) or data["repeats"] < 1:
        raise SweepError("repeats must be a whole number of at least 1")
    return data


def configurations(spec):
    """The baseline first, then each factor's other values with the rest at the baseline. [(id, params), ...]"""
    base = dict(spec["baseline"])
    found = [("baseline", base)]
    for factor in FACTORS:
        for value in spec["sweeps"][factor]:
            if value != base[factor]:
                found.append((f"{factor}={value}", {**base, factor: value}))
    return found


def drives(spec):
    """The measured drives of one configuration: each route there and back, `repeats` times. [(route, from, to)]"""
    plan = []
    for _ in range(spec["repeats"]):
        for route in spec["routes"]:
            start, goal = (route["start"]["x"], route["start"]["y"]), (route["goal"]["x"], route["goal"]["y"])
            plan.append((f"{route['id']} out", start, goal))
            plan.append((f"{route['id']} back", goal, start))
    return plan


def drive_metrics(samples, goal, status, end):
    """One drive's numbers. samples: [{"t", "x", "y", "v", "scan_min", "monitor"}] (odometry x, y; speed; the
    nearest lidar return; the collision monitor's action), 10 a second. status 4 is Nav2's success."""
    if not samples:
        return {"success": False, "seconds": 0.0, "path_m": 0.0, "mean_mps": 0.0, "peak_mps": 0.0,
                "end_error_m": None, "closest_m": None, "monitor_s": 0.0}
    seconds = samples[-1]["t"] - samples[0]["t"]
    path = sum(math.hypot(b["x"] - a["x"], b["y"] - a["y"]) for a, b in zip(samples, samples[1:]))
    period = seconds / (len(samples) - 1) if len(samples) > 1 else 0.0
    scans = [s["scan_min"] for s in samples if s["scan_min"] is not None]
    return {
        "success": status == 4,
        "seconds": round(seconds, ndigits=1),
        "path_m": round(path, ndigits=2),
        "mean_mps": round(path / seconds, ndigits=3) if seconds > 0 else 0.0,
        "peak_mps": max((s["v"] for s in samples if s["t"] > SPEED_UP_S), default=0.0),
        "end_error_m": None if end is None else round(math.hypot(end[0] - goal[0], end[1] - goal[1]), ndigits=2),
        "closest_m": round(min(scans), ndigits=2) if scans else None,
        "monitor_s": round(sum(1 for s in samples if s["monitor"] != "do_nothing") * period, ndigits=1),
    }


def run_sweep(spec, robot, *, only=None, save=None, report=None):
    """The measuring loop, with the robot behind an interface (the probe's `Sweep`, or a fake in the tests).

    robot.near(point) -> bool; robot.reposition(point) -> bool (baseline settings, not measured);
    robot.set_params(params); robot.settle(); robot.drive_measured(goal) -> (status, samples, end, recoveries).
    save(results, skipped) runs after every drive and every skip; report(result) after every measured drive.
    The baseline is set again at the end, also when a drive raises (the error still propagates).
    Returns (results, skipped).
    """
    results, skipped = [], []
    try:
        for config, params in configurations(spec):
            if only and config != only:
                continue
            for route, start, goal in drives(spec):
                if not robot.near(start) and not robot.reposition(start):
                    skipped.append({"config": config, "route": route, "why": "could not reach the start"})
                    if save:
                        save(results, skipped)
                    continue
                robot.set_params(params)
                robot.settle()  # the costmaps re-inflate
                status, samples, end, recoveries = robot.drive_measured(goal)
                results.append({"config": config, "params": params, "route": route, "status": status,
                                "recoveries": recoveries, "metrics": drive_metrics(samples, goal, status, end)})
                if report:
                    report(results[-1])
                if save:
                    save(results, skipped)
                robot.settle()
    finally:
        robot.set_params(spec["baseline"])
    return results, skipped


def _median(values):
    values = [v for v in values if v is not None]
    return round(statistics.median(values), ndigits=2) if values else None


def summarize(results):
    """results: [{"config", "params", "route", "metrics", "recoveries"}] -> one row per configuration."""
    rows = {}
    for result in results:
        row = rows.setdefault(result["config"], {"config": result["config"], "params": result["params"], "drives": []})
        row["drives"].append(result)
    summary = []
    for row in rows.values():
        made = [d["metrics"] for d in row["drives"]]
        wins = [m for m in made if m["success"]]
        summary.append({
            "config": row["config"], "params": row["params"], "drives": len(made), "successes": len(wins),
            "median_seconds": _median(m["seconds"] for m in wins),
            "median_mean_mps": _median(m["mean_mps"] for m in wins),
            "median_end_error_m": _median(m["end_error_m"] for m in wins),
            "closest_m": min((m["closest_m"] for m in made if m["closest_m"] is not None), default=None),
            "monitor_s": round(sum(m["monitor_s"] for m in made), ndigits=1),
            "recoveries": sum(d["recoveries"] for d in row["drives"]),
        })
    return summary


def render(report):
    """The summary as Markdown: one table, the baseline first."""
    meta = report["meta"]
    lines = [
        f"Spec: `{meta['spec_file']}` (version {meta['spec_version']}, sha256 `{meta['spec_sha256'][:12]}`)",
        f"Started: {meta['started_utc']} UTC - drives per configuration: {meta['drives_per_config']}",
        "",
        "| Configuration | Speed (m/s) | Inflation (m) | Goal tol. (m) | Succeeded | Median time (s) | "
        "Median speed (m/s) | End error (m) | Closest (m) | Monitor active (s) | Recoveries |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in summarize(report["results"]):
        p = row["params"]
        shown = ["-" if row[key] is None else row[key] for key in
                 ("median_seconds", "median_mean_mps", "median_end_error_m", "closest_m")]
        lines.append(
            f"| {row['config']} | {p['speed_mps']} | {p['inflation_m']} | {p['goal_tolerance_m']} | "
            f"{row['successes']} of {row['drives']} | {shown[0]} | {shown[1]} | {shown[2]} | {shown[3]} | "
            f"{row['monitor_s']} | {row['recoveries']} |"
        )
    skipped = report.get("skipped") or []
    if skipped:
        lines += ["", "Skipped (the robot could not be brought to the start, so the drive was not measured):"]
        lines += [f"- {s['config']}, {s['route']}: {s['why']}" for s in skipped]
    return "\n".join(lines) + "\n"
