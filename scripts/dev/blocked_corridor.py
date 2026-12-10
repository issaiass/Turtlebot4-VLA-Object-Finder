"""Plan 31-RP.1: a simulated corridor with a barrier across the planned path. Runs inside the application container.

  choose  -- plan the route from the robot's pose to a zone and describe a corridor with a barrier across the
             planned route `--at` metres ahead (JSON: the boxes to place in the simulator).
  measure -- plan the same route again (after the boxes are in the world) and report what the planner does.

Nothing here moves the robot: both steps only ask the planner for paths. The blocker itself is placed in the
simulator by scripts/dev/blocked_corridor.sh (the `gz` tools are in the simulation container).
"""
import argparse
import json
import math
import time
from pathlib import Path

import rclpy
import yaml
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped
from nav2_msgs.action import ComputePathToPose
from nav_msgs.msg import OccupancyGrid
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy

ZONES = Path("/ws/install/vlm_nav_bringup/share/vlm_nav_bringup/config/zones.yaml")
OCCUPIED = 65


class Probe(Node):
    def __init__(self):
        super().__init__("blocked_corridor_probe")
        self.grid = None
        self.pose = None
        self.heading = None
        latched = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                             durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(OccupancyGrid, "/map", self.on_grid, latched)
        self.create_subscription(PoseWithCovarianceStamped, "/amcl_pose", self.on_pose, latched)
        self.client = ActionClient(self, ComputePathToPose, "/compute_path_to_pose")

    def on_grid(self, msg):
        self.grid = msg

    def on_pose(self, msg):
        self.pose = (msg.pose.pose.position.x, msg.pose.pose.position.y)
        q = msg.pose.pose.orientation
        self.heading = math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))

    def wait_for(self, attribute, seconds):
        end = time.time() + seconds
        while getattr(self, attribute) is None and time.time() < end:
            rclpy.spin_once(self, timeout_sec=0.2)
        if getattr(self, attribute) is None:
            raise SystemExit(f"no {attribute} received")
        return getattr(self, attribute)

    def plan(self, start, goal, timeout_sec=15.0):
        request = ComputePathToPose.Goal()
        request.use_start = True
        request.start = stamped(start, self.get_clock().now().to_msg())
        request.goal = stamped(goal, self.get_clock().now().to_msg())
        request.planner_id = ""
        if not self.client.wait_for_server(timeout_sec=10.0):
            raise SystemExit("planner action server not up")
        sent = self.client.send_goal_async(request)
        rclpy.spin_until_future_complete(self, sent, timeout_sec=timeout_sec)
        handle = sent.result()
        if handle is None or not handle.accepted:
            return None
        done = handle.get_result_async()
        rclpy.spin_until_future_complete(self, done, timeout_sec=timeout_sec)
        if done.result() is None or done.result().result.error_code != 0:
            return None
        return [(p.pose.position.x, p.pose.position.y) for p in done.result().result.path.poses]


def stamped(xy, stamp):
    msg = PoseStamped()
    msg.header.frame_id = "map"
    msg.header.stamp = stamp
    msg.pose.position.x = float(xy[0])
    msg.pose.position.y = float(xy[1])
    msg.pose.orientation.w = 1.0
    return msg


def length(points):
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


def point_at(points, along):
    """The point `along` metres from the first path point, and the unit direction of the path there."""
    walked = 0.0
    for a, b in zip(points, points[1:]):
        step = math.dist(a, b)
        if walked + step >= along and step > 0:
            f = (along - walked) / step
            x, y = a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1])
            return (x, y), ((b[0] - a[0]) / step, (b[1] - a[1]) / step)
        walked += step
    raise SystemExit(f"the route is only {walked:.2f} m long")


def cell(grid, x, y):
    info = grid.info
    col = int((x - info.origin.position.x) / info.resolution)
    row = int((y - info.origin.position.y) / info.resolution)
    if not (0 <= col < info.width and 0 <= row < info.height):
        return None
    return grid.data[row * info.width + col]


def free_width(grid, point, normal, limit=6.0):
    """Distance from `point` to the first occupied cell on each side along `normal`, and the total."""
    step = grid.info.resolution
    sides = []
    for sign in (1.0, -1.0):
        distance = 0.0
        while distance < limit:
            x = point[0] + sign * normal[0] * distance
            y = point[1] + sign * normal[1] * distance
            value = cell(grid, x, y)
            if value is None or value >= OCCUPIED:
                break
            distance += step
        sides.append(distance)
    return sides[0], sides[1], sides[0] + sides[1]


def world_transform(map_robot, world_robot, theta):
    """Map point -> world point: rotate by theta about the origin, then shift so the robot lands on its world pose."""
    cos, sin = math.cos(theta), math.sin(theta)
    mx, my = map_robot
    shift_x = world_robot[0] - (cos * mx - sin * my)
    shift_y = world_robot[1] - (sin * mx + cos * my)

    def to_world(point):
        px, py = point
        return (cos * px - sin * py + shift_x, sin * px + cos * py + shift_y)

    return to_world


def choose(args):
    """Build a corridor on the route: two side walls `--clear` metres apart, `--length` long, centred `--at` metres
    along the planned route, and a barrier across the middle. Writes the boxes to --out."""
    probe = Probe()
    try:
        probe.wait_for("grid", seconds=30)
        start = probe.wait_for("pose", seconds=30)
        if probe.heading is None:
            raise SystemExit("no heading in the robot pose")
        zones = yaml.safe_load(ZONES.read_text())["zones"]
        goal = (zones[args.zone]["x"], zones[args.zone]["y"])
        base = probe.plan(start, goal)
        if base is None:
            raise SystemExit("no baseline path to the zone")
        if length(base) < args.at + args.length / 2 + 1.0:
            raise SystemExit(f"the route is {length(base):.2f} m: too short for the corridor")
        centre, tangent = point_at(base, args.at)
        normal = (-tangent[1], tangent[0])
        yaw = math.atan2(tangent[1], tangent[0])
        half = args.clear / 2
        t = args.thickness
        boxes = []
        for index, sign in enumerate((1.0, -1.0)):  # the two side walls, along the route
            c = (centre[0] + sign * normal[0] * (half + t / 2), centre[1] + sign * normal[1] * (half + t / 2))
            boxes.append({"name": f"rp_wall_{index}", "point": c, "yaw": yaw,
                          "size": (args.length, t, 1.0)})
        boxes.append({"name": "rp_barrier", "point": centre, "yaw": yaw + math.pi / 2,
                      "size": (args.clear, t, 1.0)})  # across the corridor
        # The map frame and the simulator's world frame differ (rotation and shift). The robot's pose in both frames
        # (`--world-pose` from Gazebo, and its map pose) gives the transform; the boxes are placed in world coordinates.
        theta = args.world_pose[2] - probe.heading
        to_world = world_transform(start, args.world_pose, theta)
        for box in boxes:
            box["point"] = to_world(box["point"])
            box["yaw"] = box["yaw"] + theta
        centre = to_world(centre)
        blocker = {"zone": args.zone, "start": start, "goal": goal, "at_m": args.at, "point": centre,
                   "clear_m": args.clear, "length_m": args.length, "base_length_m": round(length(base), ndigits=2),
                   "base_path": base, "boxes": boxes}
        Path(args.out).write_text(json.dumps(blocker))
        print(f"corridor {args.clear} m wide, {args.length} m long, centre ({centre[0]:.2f}, {centre[1]:.2f}); "
              f"route {blocker['base_length_m']} m; {len(boxes)} boxes")
    finally:
        probe.destroy_node()


def measure(args):
    probe = Probe()
    try:
        blocker = json.loads(Path(args.blocker).read_text())
        start = tuple(blocker["start"])
        goal = tuple(blocker["goal"])
        time.sleep(args.settle)  # let the lidar see the blocker and the costmap take it
        after = probe.plan(start, goal)
        point = tuple(blocker["point"])  # the middle of the corridor, where the barrier is
        result = {"zone": blocker["zone"], "base_length_m": blocker["base_length_m"], "blocked_path": after is not None}
        if after is None:
            result["outcome"] = "no route"
        else:
            closest = min(math.dist(p, point) for p in after)
            result.update({
                "new_length_m": round(length(after), ndigits=2),
                "closest_to_blocker_m": round(closest, ndigits=2),
                "outcome": "goes around" if closest > 0.5 else "still through the blocker",
            })
        print(json.dumps(result))
        Path(args.out).write_text(json.dumps(result))
    finally:
        probe.destroy_node()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    pick = commands.add_parser("choose")
    pick.add_argument("--zone", default="central crossing")
    pick.add_argument("--at", type=float, default=1.5, help="centre of the corridor, metres along the route")
    pick.add_argument("--clear", type=float, default=2.0, help="clear width of the corridor (metres)")
    pick.add_argument("--length", type=float, default=1.5, help="length of the side walls (metres)")
    pick.add_argument("--thickness", type=float, default=0.2, help="wall thickness (metres)")
    pick.add_argument("--world-pose", type=float, nargs=3, required=True, metavar=("X", "Y", "YAW"),
                      help="the robot's pose in the simulator's world frame, from Gazebo")
    pick.add_argument("--out", default="/tmp/blocker.json")
    check = commands.add_parser("measure")
    check.add_argument("--blocker", default="/tmp/blocker.json")
    check.add_argument("--settle", type=float, default=6.0)
    check.add_argument("--out", default="/tmp/blocked_result.json")
    args = parser.parse_args()
    rclpy.init()
    try:
        choose(args) if args.command == "choose" else measure(args)
    finally:
        rclpy.shutdown()


if __name__ == "__main__":
    main()
