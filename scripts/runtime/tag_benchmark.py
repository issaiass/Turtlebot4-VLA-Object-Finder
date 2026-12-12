#!/usr/bin/env python3
"""Marker correction of a drifted pose (plan tasks 33-K.2 and 33-K.3): run it on the stack, write the report.

Copies the probe into the application container and runs it. The probe drives the robot once (dock to the aisle A
stop and back) and gives AMCL wrong poses while the robot stands still; the position needs confirming again at the
gateway afterwards. The simulation profile must be up with the tag boards and the detector (the defaults) and the
robot at the dock.

  python3 scripts/runtime/tag_benchmark.py --out artifacts/benchmark/tag-correction-2026-12-12
  python3 scripts/runtime/tag_benchmark.py --rescore --out ...   # score the last recording again, no robot movement
"""
import argparse
import datetime
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src" / "vlm_nav")]
from vlm_nav.tag_report import render, summarize  # noqa: E402

COMPOSE = ["docker", "compose", "-f", "compose.yaml"]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="artifacts/benchmark/tag-correction")
    parser.add_argument("--rescore", action="store_true")
    args = parser.parse_args()
    local = ROOT / "artifacts" / "tag_probe.json"
    if not args.rescore:
        subprocess.run(COMPOSE + ["cp", str(ROOT / "scripts/dev/tag_probe.py"), "application:/tmp/tag_probe.py"],
                       check=True, cwd=ROOT, capture_output=True)
        command = "source /opt/ros/jazzy/setup.bash; python3 -u /tmp/tag_probe.py /tmp/tag_probe.json"
        if subprocess.run(COMPOSE + ["exec", "-T", "application", "bash", "-lc", command], cwd=ROOT).returncode:
            sys.exit("the probe failed")
        local.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(COMPOSE + ["cp", "application:/tmp/tag_probe.json", str(local)], check=True, cwd=ROOT,
                       capture_output=True)
    results = json.loads(local.read_text())["results"]
    generated = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds") + " UTC"
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    slim = [{k: v for k, v in r.items() if k != "rows"} for r in results]  # the per-sample rows stay in artifacts/
    (out / "tag_correction.json").write_text(json.dumps({"generated": generated, "summary": summarize(results),
                                                          "runs": slim}, indent=1) + "\n")
    report = render(results, generated)
    (out / "tag_correction.md").write_text(report)
    print(report)


if __name__ == "__main__":
    main()
