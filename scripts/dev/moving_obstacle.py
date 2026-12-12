"""Plan 30-D: a person-sized box crosses the robot's path in the simulator; record how the robot reacts.

Usage: scripts/dev/moving_obstacle.py [--baseline] [--out DIR]
  --baseline  the same drive with no obstacle, for the time to compare with.
Needs the simulation and application containers up and the robot at the dock. The robot drives from the home dock to
the central crossing (4.7 m); a 0.5 m wide box starts 2.5 m to one side of a point of that route and walks across
it at WALK_MPS, timed to reach the route when the robot does. The point and the time are measured from the baseline
drive (docs/moving_obstacle.md): the route bends north of the straight line, so the middle of the line is not on it.
After each run the robot drives back to the dock.
Map to world: read at the start from the robot's pose in both frames (the simulator's and AMCL's), so it is never stale.
"""
import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

START, GOAL = (-3.0, -1.0), (1.0, 0.0)  # map frame: the home dock and the central crossing
CROSS = (-1.03, 0.09)  # where the baseline drive was 14 s after the goal was sent, heading (0.81, 0.59)
CROSS_S = 14.0
HEADING = (0.81, 0.59)
WALK_MPS = 0.4
SIDE_M = 2.5
COMPOSE = ["docker", "compose", "-f", "compose.yaml"]


def make_to_world(map_pose, world_pose, with_turn=False):
    """map = Rot(phi) * world + t from one robot pose in both frames; returns the map-to-world function."""
    phi = map_pose[2] - world_pose[2]
    tx = map_pose[0] - (world_pose[0] * math.cos(phi) - world_pose[1] * math.sin(phi))
    ty = map_pose[1] - (world_pose[0] * math.sin(phi) + world_pose[1] * math.cos(phi))

    def to_world(x, y):
        dx, dy = x - tx, y - ty
        return dx * math.cos(phi) + dy * math.sin(phi), -dx * math.sin(phi) + dy * math.cos(phi)
    return (to_world, phi) if with_turn else to_world


def run(command, service, background=False):
    full = COMPOSE + ["exec", "-T", service, "bash", "-lc", "source /opt/ros/jazzy/setup.bash; " + command]
    if background:
        return subprocess.Popen(full, stdout=subprocess.PIPE, text=True, stdin=subprocess.DEVNULL)
    return subprocess.run(full, check=True, capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--baseline", action="store_true")
    parser.add_argument("--out", default="/tmp/claude-1000/moving_obstacle")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    name = "baseline" if args.baseline else "crossing"
    here = Path(__file__).parent
    for script, service in (("moving_obstacle_probe.py", "application"), ("moving_obstacle_mover.py", "simulation")):
        subprocess.run(COMPOSE + ["cp", str(here / script), f"{service}:/tmp/{script}"], check=True,
                       capture_output=True)
    nx, ny = -HEADING[1], HEADING[0]  # normal to the route
    delay = CROSS_S - SIDE_M / WALK_MPS  # the probe's STARTED comes when the goal is sent
    world = None
    if not args.baseline:  # read while the robot stands still, so the two poses are of the same instant
        sys.path[:0] = [str(here), str(here.parents[1] / "src" / "vlm_nav")]
        from blocked_corridor_world_pose import world_pose
        world = [float(v) for v in world_pose().split()]
    probe = run(f"python3 /tmp/moving_obstacle_probe.py {GOAL[0]} {GOAL[1]} /tmp/probe.json", "application",
                background=True)
    map_pose = None
    for line in probe.stdout:
        if line.startswith("POSE"):
            map_pose = [float(v) for v in line.split()[1:]]
        if line.strip() == "STARTED":
            break
    if not args.baseline:
        to_world = make_to_world(map_pose, world)
        a = to_world(CROSS[0] + SIDE_M * nx, CROSS[1] + SIDE_M * ny)
        b = to_world(CROSS[0] - SIDE_M * nx, CROSS[1] - SIDE_M * ny)
    if not args.baseline:
        mover = run(f"python3 /tmp/moving_obstacle_mover.py {a[0]:.3f} {a[1]:.3f} {b[0]:.3f} {b[1]:.3f} {WALK_MPS} "
                    f"{delay:.1f} 2", "simulation", background=True)
    probe.wait()
    if not args.baseline:
        mover.wait()
    subprocess.run(COMPOSE + ["cp", "application:/tmp/probe.json", str(out / f"{name}.json")], check=True,
                   capture_output=True)
    back = f"python3 /tmp/moving_obstacle_probe.py {START[0]} {START[1]} /tmp/home.json"
    run(back, "application")  # back to the dock
    result = json.loads((out / f"{name}.json").read_text())
    sys.path[:0] = [str(here.parents[1] / "src" / "vlm_nav")]
    from vlm_nav.obstacle_reaction import judge

    verdict = judge(result["samples"], GOAL, result["reached"])
    summary = {k: v for k, v in result.items() if k != "samples"} | {"obstacle": not args.baseline, **verdict}
    (out / f"{name}_summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary))
    return 0 if result["reached"] else 1


if __name__ == "__main__":
    sys.exit(main())
