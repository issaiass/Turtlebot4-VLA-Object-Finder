"""Live check of the localization early warning (plan task 33-U.3). Runs in the application container.

Usage: localization_warning_probe.py OUT.json GX GY
The robot drives to (GX, GY) with Nav2. After it has moved 0.3 m, AMCL is frozen with SIGSTOP: it stops publishing at
once while the robot keeps moving, and the Nav2 lifecycle manager does not tear the stack down (a lifecycle
`deactivate` does, and stops the robot). The probe records the uncertainty value and the health level at 10 Hz, and the
distance the robot moved since the stall (the error of the pose in use). Two seconds after the fault it resumes AMCL
(SIGCONT), cancels the goal and prints when the level first became `uncertain` and `lost`. It moves the robot.
"""
import json
import math
import subprocess
import sys
import time

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav2_msgs.action import NavigateToPose
from nav_msgs.msg import Odometry
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from std_msgs.msg import Float32, String

STALL_AFTER_M = 0.3
AMCL = ["pkill", "-{}", "-f", "nav2_amcl/amcl"]


class Probe(Node):
    def __init__(self):
        super().__init__("localization_warning_probe")
        self.odom = self.amcl = self.value = self.health = None
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        self.create_subscription(Odometry, "/odom", self._odom, qos_profile=qos_profile_sensor_data)
        self.create_subscription(PoseWithCovarianceStamped, "/amcl_pose", self._amcl, qos_profile=latched)
        self.create_subscription(Float32, "/vlm_nav/localization_uncertainty_m", self._value, qos_profile=10)
        self.create_subscription(String, "/vlm_nav/localization_health", self._health, qos_profile=10)
        self.nav = ActionClient(self, NavigateToPose, "/navigate_to_pose")

    def _odom(self, m):
        self.odom = (m.pose.pose.position.x, m.pose.pose.position.y)

    def _amcl(self, m):
        self.amcl = (m.pose.pose.position.x, m.pose.pose.position.y)

    def _value(self, m):
        self.value = m.data

    def _health(self, m):
        self.health = json.loads(m.data)

    def spin_for(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            rclpy.spin_once(self, timeout_sec=0.02)


def main():
    out, gx, gy = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
    rclpy.init()
    probe = Probe()
    probe.nav.wait_for_server(15)
    probe.spin_for(2.5)
    assert probe.value is not None and probe.health is not None, "no uncertainty value or health flag published"
    assert probe.health["healthy"], "start from a healthy flag (confirm the position first): " + probe.health["fault"]
    idle = {"value": probe.value, "health": probe.health}
    message = NavigateToPose.Goal()
    message.pose.header.frame_id = "map"
    message.pose.pose.position.x, message.pose.pose.position.y = gx, gy
    message.pose.pose.orientation.w = 1.0
    sent = probe.nav.send_goal_async(message)
    rclpy.spin_until_future_complete(probe, sent)
    handle = sent.result()
    start, stalled_at, stall_odom, samples, fault_at = probe.odom, None, None, [], None
    t0 = time.time()
    try:
        while time.time() - t0 < 60:
            probe.spin_for(0.1)
            now = time.time()
            if stalled_at is None and math.hypot(probe.odom[0] - start[0], probe.odom[1] - start[1]) >= STALL_AFTER_M:
                subprocess.run([a.format("STOP") for a in AMCL], check=True)
                stalled_at, stall_odom = time.time(), probe.odom
            moved = 0.0
            if stall_odom is not None:
                moved = math.hypot(probe.odom[0] - stall_odom[0], probe.odom[1] - stall_odom[1])
            level = probe.health["level"]
            samples.append({"t": round(now - t0, ndigits=2), "since_stall_s": None if stalled_at is None
                            else round(now - stalled_at, ndigits=2), "pose_error_m": round(moved, ndigits=3),
                            "value_m": round(probe.value, ndigits=3), "level": level,
                            "healthy": probe.health["healthy"]})
            if fault_at is None and stalled_at is not None and not probe.health["healthy"]:
                fault_at = now
            if fault_at is not None and now - fault_at > 2.0:
                break
    finally:
        subprocess.run([a.format("CONT") for a in AMCL], check=False)  # never leave AMCL frozen
    handle.cancel_goal_async()
    probe.spin_for(1.0)

    def reached(name):
        return [s for s in samples if s["level"] == name or (name == "lost" and not s["healthy"])]

    first = {name: (reached(name) or [None])[0] for name in ("uncertain", "lost")}
    json.dump({"idle": idle, "samples": samples, "first": first}, open(out, "w"))
    print("IDLE", idle)
    for name, s in first.items():
        print(name, "first at", s and s["since_stall_s"], "s after AMCL stopped; pose error",
              s and s["pose_error_m"], "m")
    print("final odom", probe.odom)


if __name__ == "__main__":
    main()
