#!/usr/bin/env python3
"""ATE and RPE of recorded pose estimates against the true pose (plan task 37-A.2). Reads files; moves no robot.

Each input is a JSON file {"rows": [{"t", "truth", "amcl", "slam", ...}]}, poses (x, y, yaw); see
vlm_nav/trajectory_error.py for the method. Without --estimate, every pose field found in the file is scored.

  python3 scripts/runtime/trajectory_error.py artifacts/fusion_drive.json
  python3 scripts/runtime/trajectory_error.py run.json --estimate slam --estimate amcl --delta-m 2 --out report
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src" / "vlm_nav")]
from vlm_nav.trajectory_error import ALIGNMENTS, render, score  # noqa: E402

KNOWN = ("slam", "amcl", "ekf", "odom")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--estimate", action="append", help="pose field to score; repeat for several")
    parser.add_argument("--align", choices=ALIGNMENTS, default="fit")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--delta-m", type=float, help="RPE over this true distance (default 1 m)")
    group.add_argument("--delta-s", type=float, help="RPE over this time instead")
    parser.add_argument("--out", type=Path, help="folder for trajectory_error.json and .md")
    args = parser.parse_args(argv)
    unit = "s" if args.delta_s is not None else "m"
    delta = args.delta_s if unit == "s" else (args.delta_m if args.delta_m is not None else 1.0)
    if delta <= 0:
        parser.error("the RPE delta must be above zero")

    reports, texts = {}, []
    for path in args.files:
        rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
        names = args.estimate or [n for n in KNOWN if any(r.get(n) is not None for r in rows)]
        report = score(rows, names, align=args.align, delta=delta, unit=unit)
        if not names or not report["samples"]:
            sys.exit(f"{path}: no row holds the truth and every estimate ({', '.join(names) or 'none found'})")
        reports[str(path)] = report
        texts.append(render(report, title=path.name))
    text = "\n".join(texts)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "trajectory_error.json").write_text(json.dumps(reports, indent=1), encoding="utf-8")
        (args.out / "trajectory_error.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
