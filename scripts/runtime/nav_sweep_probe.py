"""Navigation parameter sweep, robot side (plan task 30-P.1). Runs in the application container.

Usage: nav_sweep_probe.py SPEC.yaml OUT.json [--only CONFIG] [--repeats N]
For each configuration of the spec it sets the Nav2 parameters live, drives each route there and back, and records
the numbers of every drive (vlm_nav/nav_sweep.py). Before a measured drive the robot must stand within START_RADIUS_M
of the drive's start: if it does not, it is driven there with the baseline parameters first (not measured), which is
the fair-start rule of docs/validation.md. The baseline is restored at the end, also after an error.
The results file is rewritten after every drive.
"""
import argparse
import json
import math
import sys
import time

import rclpy
import yaml
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav2_msgs.action import NavigateToPose
from nav2_msgs.msg import CollisionMonitorState
from nav_msgs.msg import Odometry
from rcl_interfaces.msg import Parameter, ParameterType, ParameterValue
from rcl_interfaces.srv import SetParameters
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from sensor_msgs.msg import LaserScan

sys.path[:0] = ["/tmp"]
from nav_sweep import configurations, drive_metrics, drives, load_spec  # noqa: E402

START_RADIUS_M = 0.6
SETTLE_S = 2.0
ACTIONS = {0: "do_nothing", 1: "stop", 2: "slowdown", 3: "approach", 4: "limit"}
TARGETS = {  # factor -> [(node, parameter)]
    "speed_mps": [("/controller_server", "FollowPath.desired_linear_vel")],
    "inflation_m": [("/local_costmap/local_costmap", "inflation_layer.inflation_radius"),
                    ("/global_costmap/global_costmap", "inflation_layer.inflation_radius")],
    "goal_tolerance_m": [("/controller_server", "general_goal_checker.xy_goal_tolerance")],
}


class Sweep(Node):
    def __init__(self, spec):
        super().__init__("nav_sweep")
        self.spec = spec
        self.state = {"odom": None, "v": 0.0, "amcl": None, "scan_min": None, "monitor": 0}
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        self.create_subscription(Odometry, "/odom", self._odom, qos_profile=qos_profile_sensor_data)
        self.create_subscription(PoseWithCovarianceStamped, "/amcl_pose", self._amcl, qos_profile=latched)
        self.create_subscription(LaserScan, "/scan", self._scan, qos_profile=qos_profile_sensor_data)
        self.create_subscription(CollisionMonitorState, "/collision_monitor_state", self._monitor, qos_profile=10)
        self.nav = ActionClient(self, NavigateToPose, "/navigate_to_pose")
        self.setters = {node: self.create_client(SetParameters, f"{node}/set_parameters")
                        for node in {n for pairs in TARGETS.values() for n, _ in pairs}}
        self.recoveries = 0

    def _odom(self, m):
        self.state["odom"] = (m.pose.pose.position.x, m.pose.pose.position.y)
        self.state["v"] = abs(m.twist.twist.linear.x)

    def _amcl(self, m):
        self.state["amcl"] = (m.pose.pose.position.x, m.pose.pose.position.y)

    def _scan(self, m):
        ranges = [r for r in m.ranges if math.isfinite(r) and r >= m.range_min]
        self.state["scan_min"] = min(ranges) if ranges else None

    def _monitor(self, m):
        self.state["monitor"] = m.action_type

    def spin_for(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            rclpy.spin_once(self, timeout_sec=0.05)

    def set_params(self, params):
        for factor, pairs in TARGETS.items():
            for node, name in pairs:
                client = self.setters[node]
                client.wait_for_service(10)
                value = ParameterValue(type=ParameterType.PARAMETER_DOUBLE, double_value=float(params[factor]))
                request = SetParameters.Request(parameters=[Parameter(name=name, value=value)])
                future = client.call_async(request)
                rclpy.spin_until_future_complete(self, future)
                if not future.result().results[0].successful:
                    raise RuntimeError(f"{node} refused {name}: {future.result().results[0].reason}")

    def drive(self, goal, timeout, record):
        """Drive to the goal. Returns (status, samples, end). samples only when `record`."""
        message = NavigateToPose.Goal()
        message.pose.header.frame_id = "map"
        message.pose.pose.position.x, message.pose.pose.position.y = float(goal[0]), float(goal[1])
        message.pose.pose.orientation.w = 1.0
        self.recoveries = 0

        def feedback(fb):
            self.recoveries = max(self.recoveries, fb.feedback.number_of_recoveries)

        sent = self.nav.send_goal_async(message, feedback_callback=feedback)
        rclpy.spin_until_future_complete(self, sent)
        handle = sent.result()
        if not handle.accepted:
            return None, [], self.state["amcl"]
        result = handle.get_result_async()
        t0, samples, last = time.time(), [], 0.0
        while not result.done() and time.time() - t0 < timeout:
            rclpy.spin_once(self, timeout_sec=0.05)
            if record and self.state["odom"] and time.time() - last >= 0.1:
                last = time.time()
                x, y = self.state["odom"]
                samples.append({"t": round(last - t0, ndigits=2), "x": x, "y": y,
                                "v": round(self.state["v"], ndigits=3), "scan_min": self.state["scan_min"],
                                "monitor": ACTIONS.get(self.state["monitor"], "?")})
        status = result.result().status if result.done() else None
        if status is None:
            self.spin_for(0.0)
            handle.cancel_goal_async()
            self.spin_for(1.0)
        return status, samples, self.state["amcl"]

    def near(self, point):
        amcl = self.state["amcl"]
        return amcl is not None and math.hypot(amcl[0] - point[0], amcl[1] - point[1]) <= START_RADIUS_M

    def reposition(self, point):
        """The fair start: drive to `point` with the baseline parameters, not measured."""
        self.set_params(self.spec["baseline"])
        for _ in range(2):
            self.drive(point, self.spec["drive_timeout_s"], record=False)
            self.spin_for(SETTLE_S)
            if self.near(point):
                return True
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("spec")
    parser.add_argument("out")
    parser.add_argument("--only")
    parser.add_argument("--repeats", type=int)
    args = parser.parse_args()
    spec = load_spec(yaml.safe_load(open(args.spec, encoding="utf-8")))
    if args.repeats:
        spec["repeats"] = args.repeats
    rclpy.init()
    sweep = Sweep(spec)
    sweep.nav.wait_for_server(15)
    sweep.spin_for(2.0)
    results, skipped = [], []
    try:
        for config, params in configurations(spec):
            if args.only and config != args.only:
                continue
            for route, start, goal in drives(spec):
                if not sweep.near(start) and not sweep.reposition(start):
                    skipped.append({"config": config, "route": route, "why": "could not reach the start"})
                    continue
                sweep.set_params(params)
                sweep.spin_for(SETTLE_S)  # the costmaps re-inflate
                status, samples, end = sweep.drive(goal, spec["drive_timeout_s"], record=True)
                results.append({"config": config, "params": params, "route": route, "status": status,
                                "recoveries": sweep.recoveries, "metrics": drive_metrics(samples, goal, status, end)})
                print(config, route, status, results[-1]["metrics"], flush=True)
                json.dump({"results": results, "skipped": skipped}, open(args.out, "w"))
                sweep.spin_for(SETTLE_S)
    finally:
        sweep.set_params(spec["baseline"])
    json.dump({"results": results, "skipped": skipped}, open(args.out, "w"))
    print("DONE", len(results), "drives,", len(skipped), "skipped", flush=True)


if __name__ == "__main__":
    main()
