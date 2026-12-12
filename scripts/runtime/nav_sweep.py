#!/usr/bin/env python3
"""Navigation parameter sweep (plan task 30-P.1, epic 11): run it on the stack and write the report.

Copies the spec, vlm_nav/nav_sweep.py and nav_sweep_probe.py into the application container, runs the probe (it
drives the robot: run only after the operator agrees, with the robot at the dock), and writes the JSON and the
Markdown table into the output folder. The simulation profile must be up.

Examples:
  python3 scripts/runtime/nav_sweep.py --plan                       list the configurations and drives, no motion
  python3 scripts/runtime/nav_sweep.py --only baseline --repeats 1  one configuration, to try it
  python3 scripts/runtime/nav_sweep.py --out artifacts/benchmark/nav-sweep-2026-12-12
"""
import argparse
import datetime
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src" / "vlm_nav")]
from vlm_nav.nav_sweep import configurations, drives, load_spec, render  # noqa: E402

COMPOSE = ["docker", "compose", "-f", "compose.yaml"]
SPEC = ROOT / "benchmark" / "navigation_sweep.yaml"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--only")
    parser.add_argument("--repeats", type=int)
    parser.add_argument("--out", default="artifacts/benchmark/nav-sweep")
    args = parser.parse_args()
    spec = load_spec(yaml.safe_load(SPEC.read_text(encoding="utf-8")))
    if args.repeats:
        spec["repeats"] = args.repeats
    names = [name for name, _ in configurations(spec) if not args.only or name == args.only]
    per_config = len(drives(spec))
    if args.plan:
        print(f"{len(names)} configurations x {per_config} drives = {len(names) * per_config} measured drives")
        for name in names:
            print(" ", name)
        return 0
    started = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")
    for source, target in ((SPEC, "navigation_sweep.yaml"), (ROOT / "src/vlm_nav/vlm_nav/nav_sweep.py", "nav_sweep.py"),
                           (ROOT / "scripts/runtime/nav_sweep_probe.py", "nav_sweep_probe.py")):
        subprocess.run(COMPOSE + ["cp", str(source), f"application:/tmp/{target}"], check=True, capture_output=True,
                       cwd=ROOT)
    command = ("source /opt/ros/jazzy/setup.bash; python3 -u /tmp/nav_sweep_probe.py /tmp/navigation_sweep.yaml "
               "/tmp/nav_sweep.json")
    command += f" --only '{args.only}'" if args.only else ""
    command += f" --repeats {args.repeats}" if args.repeats else ""
    code = subprocess.run(COMPOSE + ["exec", "-T", "application", "bash", "-lc", command], cwd=ROOT).returncode
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run(COMPOSE + ["cp", "application:/tmp/nav_sweep.json", str(out / "raw.json")], check=True, cwd=ROOT)
    raw = json.loads((out / "raw.json").read_text())
    report = {"meta": {"spec_file": "benchmark/navigation_sweep.yaml", "spec_version": spec["version"],
                       "spec_sha256": hashlib.sha256(SPEC.read_bytes()).hexdigest(), "started_utc": started,
                       "drives_per_config": per_config},
              "results": raw["results"], "skipped": raw["skipped"]}
    (out / "nav_sweep.json").write_text(json.dumps(report, indent=1))
    (out / "nav_sweep.md").write_text(render(report))
    print((out / "nav_sweep.md").read_text())
    return code


if __name__ == "__main__":
    sys.exit(main())
