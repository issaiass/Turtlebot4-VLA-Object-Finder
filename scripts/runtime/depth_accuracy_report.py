#!/usr/bin/env python3
"""Write the depth error table (plan 10.3) from the file `scripts/dev/depth_accuracy.py` made. Measurement only.

  python3 scripts/runtime/depth_accuracy_report.py artifacts/benchmark/depth-accuracy-2026-12-13/depth_accuracy.json

Errors are the median of the frames minus the true distance, in millimetres. `spread` is the largest minus the smallest
reading over the frames: 0 means the simulated depth has no noise between frames.
"""
import json
import statistics
import sys
from pathlib import Path


def error_mm(values, truth_m):
    """(median error in mm, spread in mm) of the readings that exist, or (None, None)."""
    got = [v for v in values if v is not None]
    if not got:
        return None, None
    return (statistics.median(got) - truth_m) * 1000.0, (max(got) - min(got)) * 1000.0


def cell(value, digits=1):
    return "none" if value is None else f"{value:+.{digits}f}"


def table(report):
    lines = ["| Angle | True distance (m) | Patch error (mm) | Spread (mm) | Agent depth error (mm) "
             "| Agent depth note |", "|---|---|---|---|---|---|"]
    for row in report["rows"]:
        truth = row["distance_m"]
        patch, spread = error_mm(row["patch_m"], truth)
        agent, _ = error_mm(row["project_box_m"], truth)
        note = (row["project_box_reason"] or [""])[0].split(" (")[0].split(":")[0] if agent is None else ""
        spread_text = "-" if spread is None else f"{spread:.1f}"
        lines.append(f"| {row['angle_deg']}° | {truth:g} | {cell(patch)} | {spread_text} | {cell(agent)} | {note} |")
    return "\n".join(lines)


def main():
    path = Path(sys.argv[1])
    report = json.loads(path.read_text(encoding="utf-8"))
    text = (f"# Depth error against known distances (simulation)\n\nRobot at {report['pose']}, line of sight without "
            f"the panel {report['line_of_sight_m']:.2f} m.\n\n{table(report)}\n")
    path.with_suffix(".md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
