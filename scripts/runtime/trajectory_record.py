#!/usr/bin/env python3
"""Record a drive with the true pose, AMCL and SLAM for the trajectory error (plan task 37-A.1).

Needs the simulation profile up. It starts a second SLAM instance in the application container that publishes no
transform, so Nav2 and AMCL are not affected, and stops it afterwards. Without --route nothing moves: it only checks
that every input arrives. With --route THE ROBOT DRIVES; it must be at the dock, with no mission running.

  python3 scripts/runtime/trajectory_record.py                  # check only, the robot stays still
  python3 scripts/runtime/trajectory_record.py --route loop     # drive, record, score
"""
import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src" / "vlm_nav")]
from vlm_nav.pose_record import NO_LOOP_NODE, SHADOW_NODE, rows, shadow_params  # noqa: E402
from vlm_nav.trajectory_error import render, score  # noqa: E402

COMPOSE = ["docker", "compose", "-f", "compose.yaml"]
SETUP = "source /opt/ros/jazzy/setup.bash; "
# Map goals; "home" is added at the end. The same points as the EKF test (plan 33-F), which are known to be reachable.
ROUTES = {
    "out-and-back": [(-6.0, -8.0)],
    "loop": [(-6.0, -8.0), (1.0, 0.0)],
    "double-loop": [(-6.0, -8.0), (1.0, 0.0), (-3.0, -1.0), (-6.0, -8.0), (1.0, 0.0)],
}
HOME = (-3.0, -1.0)
PROBE_LISTENS_S = 4
PATTERN = "slam_shado[w]"  # matches the second instance only, and not the shell that looks for it


def inside(command, *, detach=False, check=True):
    flags = ["-d"] if detach else ["-T"]
    return subprocess.run(COMPOSE + ["exec", *flags, "application", "bash", "-c", command], cwd=ROOT, check=check,
                          capture_output=True, text=True)


def copy(source, target):
    subprocess.run(COMPOSE + ["cp", source, target], cwd=ROOT, check=True, capture_output=True)


def start_slam(params_file, node=SHADOW_NODE, prefix="slam"):
    if inside(f"pgrep -f '{node[:-1]}[{node[-1]}]'", check=False).returncode == 0:
        sys.exit(f"{node} is already running in the application container")
    copy(str(params_file), f"application:/tmp/{node}.yaml")
    inside(SETUP + f"exec ros2 run slam_toolbox async_slam_toolbox_node --ros-args --params-file /tmp/{node}.yaml "
           f"-r __node:={node} -r /map:=/{prefix}_map -r /map_metadata:=/{prefix}_map_metadata "
           f"-r /pose:=/{prefix}_pose > /tmp/{node}.log 2>&1", detach=True)
    time.sleep(5)
    lifecycle(node, "configure")


def lifecycle(node, change):
    inside(SETUP + f"timeout 30 ros2 lifecycle set /{node} {change}")


def stop_slam():
    inside(f"pkill -INT -f '{PATTERN}'", check=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--route", choices=sorted(ROUTES), help="drive this route (the robot moves)")
    parser.add_argument("--no-loop-closing", action="store_true", help="SLAM without loop closing")
    parser.add_argument("--compare-loop-closing", action="store_true",
                        help="run SLAM with and without loop closing side by side on the same drive")
    parser.add_argument("--name", help="name of the run (default: the route, or check)")
    parser.add_argument("--out", type=Path, default=Path("artifacts/localization"))
    args = parser.parse_args()
    name = args.name or (args.route or "check") + ("-no-loop" if args.no_loop_closing else "") \
        + ("-compare" if args.compare_loop_closing else "")
    goals = ROUTES[args.route] + [HOME] if args.route else []

    slam = yaml.safe_load((ROOT / "src/vlm_nav_bringup/config/slam.yaml").read_text(encoding="utf-8"))
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    instances = [(SHADOW_NODE, "slam", not args.no_loop_closing)]
    if args.compare_loop_closing:
        instances.append((NO_LOOP_NODE, "slam_noloop", False))
    copy(str(ROOT / "scripts/dev/pose_record_probe.py"), "application:/tmp/pose_record_probe.py")
    try:
        for node, prefix, closing in instances:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".yaml") as params:
                yaml.safe_dump(shadow_params(slam, loop_closing=closing, node=node, prefix=prefix), params)
                params.flush()
                start_slam(params.name, node, prefix)
        command = SETUP + "python3 -u /tmp/pose_record_probe.py /tmp/pose_record.json " \
            + " ".join(f"{x} {y}" for x, y in goals)
        probe = subprocess.Popen(COMPOSE + ["exec", "-T", "application", "bash", "-c", command], cwd=ROOT)
        time.sleep(PROBE_LISTENS_S)  # SLAM publishes its first pose on activation: the recorder must hear it
        for node, _, _ in instances:
            lifecycle(node, "activate")
        if probe.wait():
            sys.exit("the recording failed")
    finally:
        stop_slam()
    for node, _, _ in instances:
        copy(f"application:/tmp/{node}.log", str(out / f"{name}.{node}.txt"))
    copy("application:/tmp/pose_record.json", str(out / f"{name}.log.json"))
    record = json.loads((out / f"{name}.log.json").read_text(encoding="utf-8"))
    found = rows(record["log"])
    summary = {"route": args.route, "loop_closing": not args.no_loop_closing, "compare": args.compare_loop_closing,
               "legs": record["legs"], "rows": found}
    (out / f"{name}.json").write_text(json.dumps(summary), encoding="utf-8")
    if record["slam_tf"]:
        sys.exit("the second SLAM instance published a transform: do not use this recording")
    if not args.route:
        print("Check only: nothing moved.")
        return
    if any(leg["result"] != "succeeded" for leg in record["legs"]):
        sys.exit(f"the route was not completed: {record['legs']}")
    names = ["slam", "slam_noloop", "amcl", "odom"] if args.compare_loop_closing else ["slam", "amcl", "odom"]
    text = render(score(found, names), title=name)
    (out / f"{name}.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
