"""Plan 30-B.2: the project behaviour tree meets a goal that no path reaches.

Usage: scripts/dev/blocked_path_bt.py [--out DIR]
A closed ring of boxes surrounds the goal (1, 8). The robot is sent there from the dock with the project tree. The
ring is not in the costmap at first (the lidar sees 8 m), so the tree starts normally; once the robot is near, the
path is blocked and the recovery branch should run. The recorded node changes of the tree show whether it did
(clear, back out, wait, turn) and the robot's positions show whether the back-out moved it. The ring is removed at
the end. Needs the robot at the dock and the application restarted with the tree installed.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[2] / "src" / "vlm_nav")]
from blocked_corridor_world_pose import world_pose  # noqa: E402
from moving_obstacle import COMPOSE, make_to_world, run  # noqa: E402

GOAL = (1.0, 8.0)  # map frame
TREE = "/ws/install/vlm_nav_bringup/share/vlm_nav_bringup/config/behavior_trees/vlm_navigate_to_pose.xml"
RING_HALF_M = 1.0  # the ring's inside, from the goal to each wall
TIMEOUT_S = 330


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="/tmp/claude-1000/blocked_path_bt")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    here = Path(__file__).parent
    for script, service in (("moving_obstacle_probe.py", "application"), ("blocked_path_ring.py", "simulation")):
        subprocess.run(COMPOSE + ["cp", str(here / script), f"{service}:/tmp/{script}"], check=True,
                       capture_output=True)
    world = [float(v) for v in world_pose().split()]  # read while the robot stands still
    probe = run(f"python3 /tmp/moving_obstacle_probe.py {GOAL[0]} {GOAL[1]} /tmp/probe.json {TREE} {TIMEOUT_S}",
                "application", background=True)
    map_pose = None
    for line in probe.stdout:
        if line.startswith("POSE"):
            map_pose = [float(v) for v in line.split()[1:]]
        if line.strip() == "STARTED":
            break
    to_world, phi = make_to_world(map_pose, world, with_turn=True)
    x, y = to_world(x=GOAL[0], y=GOAL[1])
    run(f"python3 /tmp/blocked_path_ring.py create {x:.3f} {y:.3f} {-phi:.4f} {RING_HALF_M}", "simulation")
    probe.wait()
    run("python3 /tmp/blocked_path_ring.py remove", "simulation")
    subprocess.run(COMPOSE + ["cp", "application:/tmp/probe.json", str(out / "result.json")], check=True,
                   capture_output=True)
    result = json.loads((out / "result.json").read_text())
    run("python3 /tmp/moving_obstacle_probe.py -3.0 -1.0 /tmp/home.json '' 300", "application")  # back to the dock
    print(json.dumps({k: v for k, v in result.items() if k not in ("samples", "events")}))
    return 0 if result["reached"] else 1


if __name__ == "__main__":
    sys.exit(main())
