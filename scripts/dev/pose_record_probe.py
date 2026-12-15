"""Record the true pose, odometry, AMCL and the second SLAM instance (plan task 37-A.1). Runs in the application
container; scripts/runtime/trajectory_record.py starts it.

Usage: pose_record_probe.py OUT.json [X Y ...]
  With goals (map frame) it MOVES THE ROBOT: it drives to each in turn. Without goals it listens for 10 s and moves
  nothing. It refuses to drive while another navigation goal is active.
"""
import json
import math
import sys
import time

import rclpy
from action_msgs.msg import GoalStatus, GoalStatusArray
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav2_msgs.action import NavigateToPose
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from tf2_msgs.msg import TFMessage

LEG_TIMEOUT_S = 180
STANDING_S = 10.0
SPAWN_WORLD = (-3.0, -1.0)  # sim.launch.py spawns the robot here; the truth entry is picked by it
SPAWN_TOLERANCE_M = 1.5
ACTIVE = (GoalStatus.STATUS_ACCEPTED, GoalStatus.STATUS_EXECUTING, GoalStatus.STATUS_CANCELING)


def yaw_of(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def seconds(stamp):
    return stamp.sec + stamp.nanosec * 1e-9


class Recorder(Node):
    def __init__(self):
        super().__init__("pose_record_probe", parameter_overrides=[Parameter("use_sim_time", value=True)])
        self.log = {"odom": [], "truth": [], "amcl": [], "slam": [], "slam_noloop": []}
        self.slam_map = None
        self.slam_noloop_map = None
        self.truth_index = None
        self.busy = False
        self.slam_tf = 0  # transforms from the second SLAM instance: must stay 0
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        self.create_subscription(Odometry, "/odom", self._odom, qos_profile=qos_profile_sensor_data)
        self.create_subscription(TFMessage, "/ground_truth/poses", self._truth, qos_profile=10)
        self.create_subscription(PoseWithCovarianceStamped, "/amcl_pose", self._pose("amcl"), qos_profile=latched)
        self.create_subscription(PoseWithCovarianceStamped, "/slam_pose", self._pose("slam"), qos_profile=10)
        self.create_subscription(PoseWithCovarianceStamped, "/slam_noloop_pose", self._pose("slam_noloop"),
                                 qos_profile=10)
        self.create_subscription(OccupancyGrid, "/slam_map", self._map("slam_map"), qos_profile=latched)
        self.create_subscription(OccupancyGrid, "/slam_noloop_map", self._map("slam_noloop_map"), qos_profile=latched)
        self.create_subscription(TFMessage, "/tf", self._tf, qos_profile=100)
        self.create_subscription(GoalStatusArray, "/navigate_to_pose/_action/status", self._status, qos_profile=latched)
        self.nav = ActionClient(self, NavigateToPose, "/navigate_to_pose")

    def _odom(self, m):
        p = m.pose.pose
        self.log["odom"].append([seconds(m.header.stamp), p.position.x, p.position.y, yaw_of(p.orientation)])

    def _pose(self, name):
        def keep(m):
            p = m.pose.pose
            self.log[name].append([seconds(m.header.stamp), p.position.x, p.position.y, yaw_of(p.orientation)])
        return keep

    def _truth(self, m):
        poses = [(t.transform.translation.x, t.transform.translation.y, yaw_of(t.transform.rotation))
                 for t in m.transforms]
        if self.truth_index is None:
            near = [(math.hypot(p[0] - SPAWN_WORLD[0], p[1] - SPAWN_WORLD[1]), i) for i, p in enumerate(poses)]
            if near and min(near)[0] <= SPAWN_TOLERANCE_M:
                self.truth_index = min(near)[1]
        if self.truth_index is not None and self.truth_index < len(poses):
            now = self.get_clock().now().nanoseconds * 1e-9
            self.log["truth"].append([now, *poses[self.truth_index]])

    def _map(self, attribute):
        def keep(m):
            setattr(self, attribute, {"width": m.info.width, "height": m.info.height, "resolution": m.info.resolution,
                                      "origin": [m.info.origin.position.x, m.info.origin.position.y],
                                      "data": list(m.data)})
        return keep

    def _tf(self, m):
        self.slam_tf += sum(t.header.frame_id in ("slam_map", "slam_noloop_map") for t in m.transforms)

    def _status(self, m):
        self.busy = any(s.status in ACTIVE for s in m.status_list)

    def spin_for(self, duration):
        end = time.time() + duration
        while time.time() < end:
            rclpy.spin_once(self, timeout_sec=0.02)


def drive(node, goal):
    """One Nav2 goal. Returns "succeeded", "failed" or "timeout"; a goal that is left is cancelled."""
    message = NavigateToPose.Goal()
    message.pose.header.frame_id = "map"
    message.pose.pose.position.x, message.pose.pose.position.y = float(goal[0]), float(goal[1])
    message.pose.pose.orientation.w = 1.0
    sent = node.nav.send_goal_async(message)
    rclpy.spin_until_future_complete(node, sent, timeout_sec=15)
    handle = sent.result() if sent.done() else None
    if handle is None or not handle.accepted:
        return "failed"
    result = handle.get_result_async()
    end = time.time() + LEG_TIMEOUT_S
    try:
        while not result.done() and time.time() < end:
            rclpy.spin_once(node, timeout_sec=0.02)
    finally:
        if not result.done():
            rclpy.spin_until_future_complete(node, handle.cancel_goal_async(), timeout_sec=5)
    if not result.done():
        return "timeout"
    return "succeeded" if result.result().status == GoalStatus.STATUS_SUCCEEDED else "failed"


def main():
    out = sys.argv[1]
    numbers = [float(v) for v in sys.argv[2:]]
    goals = list(zip(numbers[0::2], numbers[1::2]))
    rclpy.init()
    node = Recorder()
    node.spin_for(12.0)  # the second SLAM instance is activated during this time
    missing = [k for k in ("odom", "truth", "amcl") if not node.log[k]]
    legs = []
    if goals:
        if missing:
            sys.exit(f"missing input: {', '.join(missing)} (the robot must be at the dock when the recording starts)")
        if node.busy:
            sys.exit("another navigation goal is active: not driving")
        if not node.nav.wait_for_server(15):
            sys.exit("no navigation server")
        for goal in goals:
            legs.append({"goal": goal, "result": drive(node, goal)})
            print("leg", goal, legs[-1]["result"], flush=True)
            if legs[-1]["result"] != "succeeded":
                break  # a route that was not driven as written is not comparable
            node.spin_for(2.0)
    else:
        node.spin_for(STANDING_S)
    with open(out, "w", encoding="utf-8") as handle:
        json.dump({"goals": goals, "legs": legs, "slam_tf": node.slam_tf, "log": node.log,
                   "slam_map": node.slam_map, "slam_noloop_map": node.slam_noloop_map}, handle)
    print("counts", {k: len(v) for k, v in node.log.items()}, "slam map", node.slam_map is not None,
          "slam transforms", node.slam_tf, flush=True)


if __name__ == "__main__":
    main()
