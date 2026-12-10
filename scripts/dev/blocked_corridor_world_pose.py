"""Print the robot's pose in the simulator's world frame as "X Y YAW" (for scripts/dev/blocked_corridor.sh).

Reads one pose message of the warehouse world from the simulation container: the robot is the model named turtlebot4.
"""
import math
import re
import subprocess
import sys


def field(block, name):
    found = re.search(rf"\b{name}: (-?[0-9.eE+-]+)", block)
    if not found:
        sys.exit(f"no {name} in the robot pose")
    return float(found.group(1))


def world_pose():
    text = subprocess.run(
        ["docker", "compose", "-f", "compose.yaml", "exec", "-T", "simulation", "bash", "-lc",
         "source /opt/ros/jazzy/setup.bash; timeout 15 gz topic -e -t /world/warehouse/pose/info -n 1"],
        capture_output=True, text=True, check=True).stdout
    parts = text.split('name: "turtlebot4"', maxsplit=1)
    if len(parts) < 2:
        sys.exit("the robot is not in the world pose message")
    body = parts[1].split("\nname:", maxsplit=1)[0]  # this model only
    position, orientation = body.split("orientation {", maxsplit=1)
    x, y = field(position, "x"), field(position, "y")
    yaw = 2.0 * math.atan2(field(orientation, "z"), field(orientation, "w"))
    return f"{x} {y} {yaw}"


if __name__ == "__main__":
    print(world_pose())
