#!/usr/bin/env python3
"""Fused pose against AMCL and wheel odometry (plan tasks 33-F.2 and 33-F.3): run it on the stack, write the report.

Copies the probe and the scoring module into the application container and runs the probe: it drives the robot, and
it freezes AMCL for a few seconds in the freeze runs (the position then needs confirming again at the gateway). The
simulation profile must be up with the EKF on (the default) and the robot at the dock.

  python3 scripts/runtime/fusion_benchmark.py --out artifacts/benchmark/ekf-fusion-2026-12-12
  python3 scripts/runtime/fusion_benchmark.py --freeze-runs 0   # normal driving only
"""
import argparse
import datetime
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src" / "vlm_nav")]
from vlm_nav.fusion_compare import errors, render, render_freeze_runs, summarize  # noqa: E402

COMPOSE = ["docker", "compose", "-f", "compose.yaml"]
DRIVE_GOALS = ["-6", "-8", "1", "0"]  # aisle A, then the crossing, then back to where it started
FREEZE_GOALS = ["-6", "-8"]


def run_probe(mode, goals, name):
    command = (f"source /opt/ros/jazzy/setup.bash; python3 -u /tmp/fusion_probe.py /tmp/{name}.json {mode} "
               + " ".join(goals))
    result = subprocess.run(COMPOSE + ["exec", "-T", "application", "bash", "-lc", command], cwd=ROOT)
    if result.returncode:
        sys.exit(f"the probe failed in mode {mode}")
    local = ROOT / "artifacts" / f"{name}.json"
    local.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(COMPOSE + ["cp", f"application:/tmp/{name}.json", str(local)], check=True, cwd=ROOT,
                   capture_output=True)
    return json.loads(local.read_text())["rows"]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="artifacts/benchmark/ekf-fusion")
    parser.add_argument("--freeze-runs", type=int, default=3)
    parser.add_argument("--reuse-drive", action="store_true", help="score the last normal drive, do not drive again")
    parser.add_argument("--rescore", action="store_true",
                        help="score the last recordings again (drive and freeze runs); the robot does not move")
    args = parser.parse_args()
    if not args.rescore:
        subprocess.run(COMPOSE + ["cp", str(ROOT / "scripts/dev/fusion_probe.py"), "application:/tmp/fusion_probe.py"],
                       check=True, cwd=ROOT, capture_output=True)
    started = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")
    if args.reuse_drive or args.rescore:
        normal_rows = json.loads((ROOT / "artifacts" / "fusion_drive.json").read_text())["rows"]
    else:
        normal_rows = run_probe("drive", DRIVE_GOALS, "fusion_drive")
    normal = errors(normal_rows)
    pooled, freeze_summaries, freeze_rows = [], [], 0
    for number, _ in enumerate(range(args.freeze_runs), start=1):
        if args.rescore:
            rows = json.loads((ROOT / "artifacts" / f"fusion_freeze_{number}.json").read_text())["rows"]
        else:
            rows = run_probe("freeze", FREEZE_GOALS, f"fusion_freeze_{number}")
        freeze_rows += len(rows)
        scored = errors(rows)
        pooled += scored
        freeze_summaries.append(summarize(scored, phase="frozen"))
    phases = {"Normal driving (dock, aisle A, crossing, dock)": summarize(normal)}
    for phase, title in (("drive", "Freeze runs, before the freeze"), ("frozen", "Freeze runs, AMCL frozen 3.5 s"),
                         ("after", "Freeze runs, after AMCL resumed")):
        found = summarize(pooled, phase=phase)
        if found:
            phases[title] = found
    meta = {"started_utc": started, "rows": len(normal_rows) + freeze_rows, "rate_hz": 10}
    report = {"meta": meta, "phases": phases, "freeze_runs": freeze_summaries}
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "ekf_fusion.json").write_text(json.dumps(report, indent=1))
    text = render(report) + ("\n" + render_freeze_runs(freeze_summaries) if freeze_summaries else "")
    (out / "ekf_fusion.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
