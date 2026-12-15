#!/usr/bin/env python3
"""One report over several recorded drives: ATE, RPE and SLAM map error (plan task 37-A.3). Reads files only.

  python3 scripts/runtime/localization_report.py --runs artifacts/localization --reference maps/warehouse.yaml \
      --out artifacts/benchmark/slam-amcl loop-1 loop-2 double-1
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src" / "vlm_nav")]
from vlm_nav.map_error import MATCH_M, NEAR_M, map_error, map_file_points  # noqa: E402
from vlm_nav.trajectory_error import score  # noqa: E402

ESTIMATES = ("slam", "amcl", "odom")
MEASURES = (("ATE RMSE (m)", "ate", "position_m", "rmse"), ("ATE max (m)", "ate", "position_m", "max"),
            ("ATE heading RMSE (rad)", "ate", "heading_rad", "rmse"), ("RPE RMSE (m)", "rpe", "position_m", "rmse"),
            ("RPE heading RMSE (rad)", "rpe", "heading_rad", "rmse"))


def spread(values):
    return f"{sum(values) / len(values):.3f} ({min(values):.3f} to {max(values):.3f})"


def estimates_of(run):
    return ESTIMATES[:1] + (("slam_noloop",) if "slam_noloop" in run["estimates"] else ()) + ESTIMATES[1:]


def render(report):
    routes = {}
    for name, run in report.items():
        routes.setdefault(run["route"], []).append(name)
    lines = ["Each cell: mean over the runs (lowest to highest). ATE with `fit` alignment, RPE over 1 m.", ""]
    for route, names in routes.items():
        path = [report[n]["path_m"] for n in names]
        lines += [f"### Route `{route}`: {len(names)} runs, {min(path):.1f} to {max(path):.1f} m", "",
                  "| Estimate | " + " | ".join(m[0] for m in MEASURES) + " |", "|---" * (len(MEASURES) + 1) + "|"]
        for estimate in estimates_of(report[names[0]]):
            cells = [spread([report[n]["estimates"][estimate][part][kind][key] for n in names])
                     for _title, part, kind, key in MEASURES]
            lines.append(f"| {estimate} | " + " | ".join(cells) + " |")
        lines.append("")
    lines += ["### SLAM map against the reference map", "",
              f"Wall cells of each SLAM map against the nearest wall of the reference. Matched: within {MATCH_M} m; "
              "median and 95th percentile are over the matched cells.", "",
              f"| Run | Wall cells | Matched | Within {NEAR_M} m | Median (m) | 95th pct (m) |",
              "|---|---|---|---|---|---|"]
    for name, run in report.items():
        for label, m in [(name, run["map"])] + ([(name + " no loop closing", run["map_noloop"])]
                                               if "map_noloop" in run else []):
            lines.append(row(label, m))
    return "\n".join(lines) + "\n"


def row(name, m):
    return (f"| {name} | {m['cells']} | {m['matched_share']:.0%} | {m['near_share']:.0%} | "
            f"{m['median_m']:.3f} | {m['p95_m']:.3f} |")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("names", nargs="+", help="run names, as given to trajectory_record.py")
    parser.add_argument("--runs", type=Path, default=Path("artifacts/localization"))
    parser.add_argument("--reference", type=Path, required=True, help="map_server yaml of the reference map")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    reference = map_file_points(args.reference)
    report = {}
    for name in args.names:
        run = json.loads((args.runs / f"{name}.json").read_text(encoding="utf-8"))
        log = json.loads((args.runs / f"{name}.log.json").read_text(encoding="utf-8"))
        both = bool(run.get("compare"))
        result = score(run["rows"], list(estimates_of({"estimates": ["slam_noloop"] if both else []})))
        result.update({"route": run["route"], "loop_closing": run["loop_closing"],
                       "map": map_error(log["slam_map"], reference, run["rows"])})
        if both:
            result["map_noloop"] = map_error(log["slam_noloop_map"], reference, run["rows"])
        report[name] = result
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "slam_amcl.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    text = render(report)
    (args.out / "slam_amcl.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
