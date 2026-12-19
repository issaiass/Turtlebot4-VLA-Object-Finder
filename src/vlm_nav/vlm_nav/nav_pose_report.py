"""Scores the route drives of scripts/dev/ekf_nav_probe.py, with Nav2 steering by AMCL and by the EKF (plan 37-F.2).

Each line of a recording is one drive. This pools the drives of one recording and puts two recordings side by side. It
reads files and moves nothing. A drive that did not run (`invalid`) is counted and left out of every other number.
"""
import json

ESTIMATES = ("tf", "amcl", "ekf")


def load(path):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _pooled(drives, estimate, kind):
    """Mean over all samples, mean of the drives' 95th percentiles, and the largest error, for one estimate."""
    parts = [d["errors"][estimate][kind] for d in drives if d.get("errors", {}).get(estimate, {}).get(kind)]
    samples = sum(p["n"] for p in parts)
    if not samples:
        return None
    return {"mean": sum(p["mean"] * p["n"] for p in parts) / samples,
            "p95": sum(p["p95"] for p in parts) / len(parts), "max": max(p["max"] for p in parts), "samples": samples}


def summarize(records, kind="routes"):
    """`kind` is the set to score: "routes" (healthy drives) or "freeze" (AMCL stopped during the drive)."""
    drives = [r for r in records if r.get("set") == kind and "invalid" not in r]
    settled = [d["settled_s"] for d in drives if d.get("settled_s") is not None]
    goal = [d["true_distance_to_goal_m"] for d in drives]
    return {
        "drives": len(drives),
        "invalid": sum(1 for r in records if "invalid" in r),
        "arrived": sum(1 for d in drives if d["arrived"]),
        "within_tolerance": sum(1 for d in drives if d["within_tolerance"]),
        "failed": [d["goal"] for d in drives if not d["arrived"]],
        "froze": sum(1 for d in drives if d.get("froze")),
        "goal_error_m": None if not goal else {"mean": sum(goal) / len(goal), "max": max(goal)},
        "seconds_mean": None if not drives else sum(d["seconds"] for d in drives) / len(drives),
        "settled_never": sum(1 for d in drives if d.get("settled_s") is None),
        "settled_s_mean": None if not settled else sum(settled) / len(settled),
        "position": {e: _pooled(drives, e, "position_m") for e in ESTIMATES},
        "heading": {e: _pooled(drives, e, "heading_rad") for e in ESTIMATES},
    }


def _cell(value, digits=3):
    return "-" if value is None else f"{value:.{digits}f}"


def table(off, on):
    """Markdown comparing two summaries: `off` is AMCL's transform (the default), `on` is the EKF's."""
    rows = [
        ("Drives run (invalid)", f"{off['drives']} ({off['invalid']})", f"{on['drives']} ({on['invalid']})"),
        ("Drives that reported arrival", f"{off['arrived']} of {off['drives']}", f"{on['arrived']} of {on['drives']}"),
        ("Robot within 0.25 m of the goal", f"{off['within_tolerance']} of {off['drives']}",
         f"{on['within_tolerance']} of {on['drives']}"),
    ]
    for label, key in (("Goal error, true, mean (m)", "mean"), ("Goal error, true, worst (m)", "max")):
        rows.append((label, _cell((off["goal_error_m"] or {}).get(key)), _cell((on["goal_error_m"] or {}).get(key))))
    rows.append(("Drive time, mean (s)", _cell(off["seconds_mean"], digits=1), _cell(on["seconds_mean"], digits=1)))
    rows.append(("Seconds until Nav2's pose is right after the start is set, mean",
                 _cell(off["settled_s_mean"], digits=1), _cell(on["settled_s_mean"], digits=1)))
    for name, label in (("tf", "what Nav2 steers by"), ("amcl", "AMCL"), ("ekf", "EKF")):
        for kind, unit, key in (("position", "m", "mean"), ("position", "m", "p95"), ("position", "m", "max")):
            rows.append((f"Position error of {label}, {key} ({unit})",
                         _cell((off[kind][name] or {}).get(key)), _cell((on[kind][name] or {}).get(key))))
    lines = ["| | Nav2 on AMCL | Nav2 on the EKF |", "|---|---|---|"]
    lines += [f"| {label} | {a} | {b} |" for label, a, b in rows]
    return "\n".join(lines)
