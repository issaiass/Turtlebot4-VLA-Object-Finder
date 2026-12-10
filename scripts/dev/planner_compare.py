"""Plan 31-G.1: compare the Nav2 global planners on the warehouse map. Planning only: the robot does not move.

Run inside the application container (see docs/planner_comparison.md). It starts its own planner_server with three
planners (NavFn, Smac 2D, Theta*) on a separate node name, reads the current map, picks random free start/goal pairs
(fixed seed), asks each planner for a path, and writes one JSON line per request to the output file, plus a summary.
"""
import argparse
import json
import math
import random
import subprocess
import time

import rclpy
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from geometry_msgs.msg import PoseStamped
from nav2_msgs.action import ComputePathToPose
from nav_msgs.msg import OccupancyGrid

NODE = "planner_compare"
PLANNERS = {
    "NavFn": "nav2_navfn_planner::NavfnPlanner",
    "SmacPlanner2D": "nav2_smac_planner::SmacPlanner2D",
    "ThetaStar": "nav2_theta_star_planner::ThetaStarPlanner",
}
PARAMS = f"""
{NODE}:
  ros__parameters:
    use_sim_time: true
    planner_plugins: [{", ".join(PLANNERS)}]
    expected_planner_frequency: 20.0
    costmap_update_timeout: 1.0
    NavFn:
      plugin: "{PLANNERS['NavFn']}"
      tolerance: 0.5
      use_astar: false
      allow_unknown: true
    SmacPlanner2D:
      plugin: "{PLANNERS['SmacPlanner2D']}"
      tolerance: 0.5
      downsample_costmap: false
      allow_unknown: true
      max_iterations: 1000000
      max_on_approach_iterations: 1000
      max_planning_time: 5.0
      cost_travel_multiplier: 2.0
      use_final_approach_orientation: false
    ThetaStar:
      plugin: "{PLANNERS['ThetaStar']}"
      how_many_corners: 8
      w_euc_cost: 1.0
      w_traversal_cost: 2.0
      w_heuristic_cost: 1.0
      use_final_approach_orientation: false
"""


class Comparer(Node):
    def __init__(self):
        super().__init__("planner_compare_client")
        self.map = None
        self.create_subscription(OccupancyGrid, "/map", self.on_map,
                                 QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                                            durability=DurabilityPolicy.TRANSIENT_LOCAL))
        self.client = ActionClient(self, ComputePathToPose, f"/{NODE}/compute_path_to_pose")

    def on_map(self, msg):
        self.map = msg

    def free_cells(self):
        grid = self.map
        w, h = grid.info.width, grid.info.height
        res, ox, oy = grid.info.resolution, grid.info.origin.position.x, grid.info.origin.position.y
        cells = [(i, j) for j in range(h) for i in range(w) if grid.data[j * w + i] == 0]
        return cells, res, ox, oy

    def plan(self, planner, start, goal, timeout_sec):
        request = ComputePathToPose.Goal()
        request.planner_id = planner
        request.use_start = True
        request.start = pose(start, self.get_clock().now().to_msg())
        request.goal = pose(goal, self.get_clock().now().to_msg())
        began = time.monotonic()
        sent = self.client.send_goal_async(request)
        rclpy.spin_until_future_complete(self, sent, timeout_sec=timeout_sec)
        handle = sent.result()
        if handle is None or not handle.accepted:
            return {"ok": False, "reason": "rejected", "secs": time.monotonic() - began}
        done = handle.get_result_async()
        rclpy.spin_until_future_complete(self, done, timeout_sec=timeout_sec)
        secs = time.monotonic() - began
        if done.result() is None:
            return {"ok": False, "reason": "timeout", "secs": secs}
        path = done.result().result.path
        points = path.poses
        length = sum(math.dist((a.pose.position.x, a.pose.position.y), (b.pose.position.x, b.pose.position.y))
                     for a, b in zip(points, points[1:]))
        ok = bool(points) and math.dist((points[-1].pose.position.x, points[-1].pose.position.y), goal) < 0.6
        return {"ok": ok, "reason": "" if ok else "no path to goal", "secs": secs, "length_m": round(length, ndigits=3),
                "poses": len(points)}


def pose(xy, stamp):
    msg = PoseStamped()
    msg.header.frame_id = "map"
    msg.header.stamp = stamp
    msg.pose.position.x, msg.pose.position.y = xy[0], xy[1]
    msg.pose.orientation.w = 1.0
    return msg


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pairs", type=int, default=30)
    parser.add_argument("--min-m", type=float, default=4.0, help="straight-line distance of each pair, at least this")
    parser.add_argument("--seed", type=int, default=31)
    parser.add_argument("--out", default="/tmp/planner_compare.jsonl")
    args = parser.parse_args()
    params_path = "/tmp/planner_compare_params.yaml"
    with open(params_path, "w") as handle:
        handle.write(PARAMS)
    # The action names are remapped explicitly: without it the server took the root names that Nav2 uses.
    server = subprocess.Popen(["/opt/ros/jazzy/lib/nav2_planner/planner_server", "--ros-args", "-r", f"__node:={NODE}",
                               "-r", f"compute_path_to_pose:=/{NODE}/compute_path_to_pose",
                               "-r", f"compute_path_through_poses:=/{NODE}/compute_path_through_poses",
                               "--params-file", params_path])
    rclpy.init()
    node = Comparer()
    try:
        for state in ("configure", "activate"):
            for _attempt in range(10):  # the server needs a few seconds before it accepts transitions
                time.sleep(2)
                if subprocess.run(["ros2", "lifecycle", "set", f"/{NODE}", state], capture_output=True).returncode == 0:
                    break
            else:
                raise SystemExit(f"could not {state} {NODE}")
        rng = random.Random(args.seed)
        end = time.time() + 60
        while node.map is None and time.time() < end:
            rclpy.spin_once(node, timeout_sec=0.5)
        if node.map is None:
            raise SystemExit("no /map received")
        print("map received, waiting for planner", flush=True)
        if not node.client.wait_for_server(timeout_sec=20):
            raise SystemExit("planner action server not up")
        cells, res, ox, oy = node.free_cells()
        to_world = lambda c: (ox + (c[0] + 0.5) * res, oy + (c[1] + 0.5) * res)  # noqa: E731
        pairs = []
        while len(pairs) < args.pairs:
            a, b = to_world(rng.choice(cells)), to_world(rng.choice(cells))
            if math.dist(a, b) >= args.min_m:
                pairs.append((a, b))
        results = []
        print(f"{len(cells)} free cells, {len(pairs)} pairs", flush=True)
        with open(args.out, "w") as out:
            for index, (start, goal) in enumerate(pairs):
                for name in PLANNERS:
                    straight = round(math.dist(start, goal), ndigits=3)
                    row = {"pair": index, "planner": name, "start": start, "goal": goal, "straight_m": straight,
                           **node.plan(name, start, goal, timeout_sec=15.0)}
                    results.append(row)
                    out.write(json.dumps(row) + "\n")
        for name in PLANNERS:
            mine = [r for r in results if r["planner"] == name]
            okay = [r for r in mine if r["ok"]]
            secs = sorted(r["secs"] for r in mine)
            ratio = [r["length_m"] / r["straight_m"] for r in okay]
            if not okay:
                print(f"{name:14s} ok 0/{len(mine)}")
                continue
            print(f"{name:14s} ok {len(okay)}/{len(mine)}  median time {secs[len(secs) // 2] * 1000:.0f} ms  "
                  f"max {secs[-1] * 1000:.0f} ms  length/straight median {sorted(ratio)[len(ratio) // 2]:.3f}")
    finally:
        node.destroy_node()
        rclpy.shutdown()
        server.terminate()  # the binary itself (not a wrapper), so the node really goes away
        server.wait(timeout=20)


if __name__ == "__main__":
    main()
