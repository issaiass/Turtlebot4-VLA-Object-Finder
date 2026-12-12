"""Scoring the fused pose against AMCL and wheel odometry (plan tasks 33-F.2 and 33-F.3). No ROS import.

Rows come from scripts/dev/fusion_probe.py: {"t", "phase", "amcl", "ekf", "odom", "truth"}, each pose (x, y, yaw) in
its own frame. AMCL and the EKF are both in the map frame and are used as they are. The wheel odometry (odom frame)
and the ground truth (world frame) are aligned to the AMCL pose at the first row, one rigid transform each. Their
errors are therefore drift relative to the start pose, and the start error is zero by construction. A constant error
that AMCL has at the start is not measured. The EKF is not aligned on purpose: aligning it at one sample would turn
a lag at that sample into an error for the whole run (this happened in the first scoring, 2026-12-12).
"""
import math

ESTIMATORS = ("amcl", "ekf", "odom")


def wrap(angle):
    return math.atan2(math.sin(angle), math.cos(angle))


def aligner(reference, other):
    """A function that maps poses in `other`'s frame into the frame of `reference`, given both at the same instant."""
    rotation = wrap(reference[2] - other[2])
    cos, sin = math.cos(rotation), math.sin(rotation)
    tx = reference[0] - (cos * other[0] - sin * other[1])
    ty = reference[1] - (sin * other[0] + cos * other[1])

    def apply(pose):
        return (cos * pose[0] - sin * pose[1] + tx, sin * pose[0] + cos * pose[1] + ty, wrap(pose[2] + rotation))

    return apply


def errors(rows):
    """Per row: position error in metres and heading error in radians of each estimator against the truth.

    Rows with a missing pose are skipped. The first complete row anchors the alignment."""
    complete = [r for r in rows if all(r.get(k) is not None for k in (*ESTIMATORS, "truth"))]
    if not complete:
        return []
    first = complete[0]
    to_map = {name: aligner(first["amcl"], first[name]) for name in ("odom", "truth")}
    out = []
    for row in complete:
        truth = to_map["truth"](row["truth"])
        entry = {"t": row["t"], "phase": row.get("phase", "")}
        for name in ESTIMATORS:
            pose = row[name] if name in ("amcl", "ekf") else to_map[name](row[name])
            entry[name] = (math.hypot(pose[0] - truth[0], pose[1] - truth[1]), abs(wrap(pose[2] - truth[2])))
        out.append(entry)
    return out


def _percentile(sorted_values, fraction):
    return sorted_values[min(len(sorted_values) - 1, int(fraction * len(sorted_values)))]


def summarize(error_rows, phase=None):
    """{estimator: {"n", "mean_m", "p95_m", "max_m", "end_m", "mean_rad", "max_rad", "end_rad"}} over the rows of a
    phase (all rows when None). end_* is the last row of the phase."""
    rows = [r for r in error_rows if phase is None or r["phase"] == phase]
    if not rows:
        return {}
    summary = {}
    for name in ESTIMATORS:
        position = sorted(r[name][0] for r in rows)
        heading = sorted(r[name][1] for r in rows)
        summary[name] = {
            "n": len(rows), "mean_m": round(sum(position) / len(position), ndigits=3),
            "p95_m": round(_percentile(position, fraction=0.95), ndigits=3), "max_m": round(position[-1], ndigits=3),
            "end_m": round(rows[-1][name][0], ndigits=3), "mean_rad": round(sum(heading) / len(heading), ndigits=3),
            "max_rad": round(heading[-1], ndigits=3), "end_rad": round(rows[-1][name][1], ndigits=3),
        }
    return summary


def render(report):
    """The comparison as Markdown. report: {"meta": {...}, "phases": {name: summary}}."""
    meta = report["meta"]
    lines = [f"Run: {meta['started_utc']} UTC, {meta['rows']} samples at {meta['rate_hz']} Hz.", ""]
    for phase, summary in report["phases"].items():
        lines += [f"### {phase}", "",
                  "| Estimate | Mean (m) | 95th pct (m) | Max (m) | At end (m) | Mean heading (rad) | "
                  "Max heading (rad) |",
                  "|---|---|---|---|---|---|---|"]
        for name in ESTIMATORS:
            s = summary.get(name)
            if s:
                lines.append(f"| {name} | {s['mean_m']} | {s['p95_m']} | {s['max_m']} | {s['end_m']} | "
                             f"{s['mean_rad']} | {s['max_rad']} |")
        lines.append("")
    return "\n".join(lines)


def render_freeze_runs(runs):
    """One table of the error at the end of each freeze. runs: [summary of the 'frozen' phase] (see summarize)."""
    lines = ["### End of each freeze", "",
             "| Run | AMCL, stale (m) | EKF (m) | Wheel odometry (m) | EKF heading (rad) | Odometry heading (rad) |",
             "|---|---|---|---|---|---|"]
    for number, summary in enumerate(runs, start=1):
        if not summary:
            lines.append(f"| {number} | - | - | - | - | - |")
            continue
        lines.append(f"| {number} | {summary['amcl']['end_m']} | {summary['ekf']['end_m']} | "
                     f"{summary['odom']['end_m']} | {summary['ekf']['end_rad']} | {summary['odom']['end_rad']} |")
    return "\n".join(lines) + "\n"
