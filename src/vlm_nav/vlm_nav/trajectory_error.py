"""Absolute trajectory error (ATE) and relative pose error (RPE) of pose estimates (plan task 37-A.2). No ROS import.

Rows are {"t": seconds, "truth": pose, <estimate name>: pose, ...}, each pose (x, y, yaw) in its own frame, as
scripts/dev/fusion_probe.py writes them. Only rows that hold the truth and every requested estimate are used, so the
estimates are compared on the same samples.

ATE: the error of each pose after one rigid transform (rotation and shift, no scale) is applied to the whole estimate.
  "fit"    the transform that minimises the squared position error over all samples (the usual ATE). A constant offset
           of the estimate is removed with it, so it is not measured.
  "first"  the transform that puts the first estimate on the first truth pose: drift since the start.
  "none"   no transform: both are already in the same frame.
RPE: the error of the motion between two samples, seen from the first of the two. It needs no alignment. The second
sample is the first one at least delta metres further along the true path, or delta seconds later.
"""
import math

from vlm_nav.fusion_compare import aligner, wrap

ALIGNMENTS = ("fit", "first", "none")
MOVED_M = 0.01  # in distance mode a standing robot does not start the same pair again and again


def usable(rows, estimates):
    """The rows that hold the truth and every estimate."""
    return [r for r in rows if all(r.get(k) is not None for k in ("truth", *estimates))]


def fit_transform(truth, estimate):
    """A function that maps estimate poses onto the truth, least squares over the positions of all samples."""
    n = len(truth)
    ex, ey = sum(p[0] for p in estimate) / n, sum(p[1] for p in estimate) / n
    tx, ty = sum(p[0] for p in truth) / n, sum(p[1] for p in truth) / n
    dot = cross = 0.0
    for e, t in zip(estimate, truth):
        ax, ay, bx, by = e[0] - ex, e[1] - ey, t[0] - tx, t[1] - ty
        dot += ax * bx + ay * by
        cross += ax * by - ay * bx
    if math.hypot(dot, cross) < 1e-9:  # the positions do not fix a rotation (no motion): take it from the headings
        turns = [t[2] - e[2] for e, t in zip(estimate, truth)]
        rotation = math.atan2(sum(math.sin(a) for a in turns), sum(math.cos(a) for a in turns))
    else:
        rotation = math.atan2(cross, dot)
    # the estimate centroid, rotated, lands on the truth centroid
    return aligner((tx, ty, rotation), (ex, ey, 0.0))


def relative(a, b):
    """Pose b as seen from pose a."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    cos, sin = math.cos(a[2]), math.sin(a[2])
    return (cos * dx + sin * dy, -sin * dx + cos * dy, wrap(b[2] - a[2]))


def statistics(values):
    """RMSE, mean, median, 95th percentile and maximum of a list of non-negative errors; {} when it is empty."""
    if not values:
        return {}
    ordered = sorted(values)
    n = len(ordered)
    return {
        "n": n,
        "rmse": math.sqrt(sum(v * v for v in ordered) / n),
        "mean": sum(ordered) / n,
        "median": (ordered[(n - 1) // 2] + ordered[n // 2]) / 2,
        "p95": ordered[min(n - 1, int(0.95 * n))],
        "max": ordered[-1],
    }


def ate(rows, name, align="fit"):
    """{"position_m": statistics, "heading_rad": statistics} of one estimate. `rows` are already usable rows."""
    if align not in ALIGNMENTS:
        raise ValueError(f"align must be one of {ALIGNMENTS}, not {align!r}")
    if not rows:
        return {"position_m": {}, "heading_rad": {}}
    truth, estimate = [r["truth"] for r in rows], [r[name] for r in rows]
    if align == "fit":
        estimate = [fit_transform(truth, estimate)(p) for p in estimate]
    elif align == "first":
        to_truth = aligner(truth[0], estimate[0])
        estimate = [to_truth(p) for p in estimate]
    return {
        "position_m": statistics([math.hypot(e[0] - t[0], e[1] - t[1]) for e, t in zip(estimate, truth)]),
        "heading_rad": statistics([abs(wrap(e[2] - t[2])) for e, t in zip(estimate, truth)]),
    }


def pairs(rows, delta, unit="m"):
    """Index pairs (i, j) for the RPE: j is the first sample at least `delta` metres ("m", along the true path) or
    seconds ("s") after i. A start that has no such sample is left out."""
    if delta <= 0:
        raise ValueError("delta must be above zero")
    if unit not in ("m", "s"):
        raise ValueError(f"unit must be 'm' or 's', not {unit!r}")
    if unit == "s":
        along = [r["t"] for r in rows]
    else:
        along = [0.0]
        for before, after in zip(rows, rows[1:]):
            along.append(along[-1] + math.dist(before["truth"][:2], after["truth"][:2]))
    found, j, last_start = [], 0, None
    for i, start in enumerate(along):
        if unit == "m" and last_start is not None and start - last_start < MOVED_M:
            continue
        while j < len(along) and along[j] - start < delta - 1e-9:
            j += 1
        if j == len(along):
            break
        found.append((i, j))
        last_start = start
    return found


def rpe(rows, name, delta=1.0, unit="m"):
    """{"position_m": statistics, "heading_rad": statistics} of the motion error over `delta`."""
    position, heading = [], []
    for i, j in pairs(rows, delta, unit):
        true_motion = relative(rows[i]["truth"], rows[j]["truth"])
        estimated = relative(rows[i][name], rows[j][name])
        error = relative(true_motion, estimated)
        position.append(math.hypot(error[0], error[1]))
        heading.append(abs(error[2]))
    return {"position_m": statistics(position), "heading_rad": statistics(heading)}


def score(rows, estimates, align="fit", delta=1.0, unit="m"):
    """The report for one recording: {"samples", "skipped", "path_m", "align", "delta", "unit", "estimates"}."""
    kept = usable(rows, estimates)
    path = sum(math.dist(a["truth"][:2], b["truth"][:2]) for a, b in zip(kept, kept[1:]))
    return {
        "samples": len(kept), "skipped": len(rows) - len(kept), "path_m": path,
        "align": align, "delta": delta, "unit": unit,
        "estimates": {name: {"ate": ate(kept, name, align), "rpe": rpe(kept, name, delta, unit)}
                      for name in estimates},
    }


def render(report, title):
    """One recording as Markdown."""
    lines = [f"### {title}", "",
             f"{report['samples']} samples ({report['skipped']} skipped), true path {report['path_m']:.1f} m. "
             f"ATE alignment: {report['align']}. RPE over {report['delta']:g} {report['unit']}.", "",
             "| Estimate | ATE RMSE (m) | ATE median (m) | ATE max (m) | ATE heading RMSE (rad) | "
             "RPE RMSE (m) | RPE max (m) | RPE heading RMSE (rad) | RPE pairs |",
             "|---|---|---|---|---|---|---|---|---|"]

    def cell(stats, key):
        return f"{stats[key]:.3f}" if stats else "-"

    for name, result in report["estimates"].items():
        a, r = result["ate"], result["rpe"]
        lines.append(
            f"| {name} | {cell(a['position_m'], 'rmse')} | {cell(a['position_m'], 'median')} | "
            f"{cell(a['position_m'], 'max')} | {cell(a['heading_rad'], 'rmse')} | {cell(r['position_m'], 'rmse')} | "
            f"{cell(r['position_m'], 'max')} | {cell(r['heading_rad'], 'rmse')} | {r['position_m'].get('n') or 0} |")
    return "\n".join(lines) + "\n"
