"""Record odometry, the AMCL pose and AMCL's covariance together while the robot drives (plan task 33-U).

Runs in the application container. Usage: localization_drift_probe.py OUT.json X Y [X Y ...]
Drives from where the robot is to each goal in turn with Nav2, then back to the first start, recording 10 samples a
second. The analysis is vlm_nav/uncertainty.py (drift_per_metre); this script only records. It moves the robot.
"""
import json
import math
import sys
import time

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav2_msgs.action import NavigateToPose
from nav_msgs.msg import Odometry
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data

TIMEOUT_S = 150


def yaw_of(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


class Probe(Node):
    def __init__(self):
        super().__init__("localization_drift_probe")
        self.odom = self.amcl = None
        self.amcl_count = 0
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        self.create_subscription(Odometry, "/odom", self._odom, qos_profile=qos_profile_sensor_data)
        self.create_subscription(PoseWithCovarianceStamped, "/amcl_pose", self._amcl, qos_profile=latched)
        self.nav = ActionClient(self, NavigateToPose, "/navigate_to_pose")

    def _odom(self, m):
        p = m.pose.pose
        self.odom = (p.position.x, p.position.y, yaw_of(p.orientation))

    def _amcl(self, m):
        p, c = m.pose.pose, m.pose.covariance
        self.amcl = (p.position.x, p.position.y, yaw_of(p.orientation), c[0], c[7], c[35])
        self.amcl_count += 1

    def spin_for(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            rclpy.spin_once(self, timeout_sec=0.05)

    def drive(self, goal, samples, leg):
        message = NavigateToPose.Goal()
        message.pose.header.frame_id = "map"
        message.pose.pose.position.x, message.pose.pose.position.y = float(goal[0]), float(goal[1])
        message.pose.pose.orientation.w = 1.0
        sent = self.nav.send_goal_async(message)
        rclpy.spin_until_future_complete(self, sent)
        result = sent.result().get_result_async()
        t0, last = time.time(), 0.0
        while not result.done() and time.time() - t0 < TIMEOUT_S:
            rclpy.spin_once(self, timeout_sec=0.05)
            if self.odom and self.amcl and time.time() - last >= 0.1:
                last = time.time()
                samples.append({"t": round(last, ndigits=2), "leg": leg, "odom": self.odom, "amcl": self.amcl,
                                "amcl_count": self.amcl_count})
        return result.result().status if result.done() else None


def main():
    out, numbers = sys.argv[1], [float(v) for v in sys.argv[2:]]
    goals = list(zip(numbers[0::2], numbers[1::2]))
    rclpy.init()
    probe = Probe()
    probe.nav.wait_for_server(15)
    probe.spin_for(2.0)
    home = (probe.amcl[0], probe.amcl[1])
    samples, legs = [], []
    for index, goal in enumerate(goals + [home]):
        legs.append({"leg": index, "goal": goal, "status": probe.drive(goal, samples, index)})
        probe.spin_for(1.0)
    json.dump({"legs": legs, "samples": samples}, open(out, "w"))
    print("DONE", legs, len(samples), "samples", flush=True)


if __name__ == "__main__":
    main()
