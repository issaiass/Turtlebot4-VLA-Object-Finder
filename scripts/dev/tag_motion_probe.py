"""How good is a tag sighting while the robot moves? (plan 33-K, docs/tag_localization.md)

Runs in the application container, next to a tag_localizer started with `-p log_all:=true -p log_file:=PATH`. It drives
the robot (dock, aisle A stop, dock) and records the true pose and its speed at 20 Hz in simulation time, so that every
sighting the localizer logged can be compared with where the robot really was at the time of the image.
Usage: tag_motion_probe.py TRUTH.json
"""
import json
import math
import sys
import time

import rclpy
from nav2_msgs.action import NavigateToPose
from rclpy.action import ActionClient
from rclpy.node import Node
from tf2_msgs.msg import TFMessage

SPAWN_WORLD = (-3.0, -1.0)
GOALS = [(-6.0, -8.0, -math.pi / 2), (-3.0, -1.0, 0.0)]


def yaw_of(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


class Probe(Node):
    def __init__(self):
        sim_time = rclpy.parameter.Parameter("use_sim_time", value=True)
        super().__init__("tag_motion_probe", parameter_overrides=[sim_time])
        self.index, self.rows = None, []
        self.create_subscription(TFMessage, "/ground_truth/poses", self._truth, qos_profile=10)
        self.nav = ActionClient(self, NavigateToPose, "/navigate_to_pose")

    def _truth(self, m):
        poses = [(t.transform.translation.x, t.transform.translation.y, yaw_of(t.transform.rotation))
                 for t in m.transforms]
        if self.index is None:
            near = [(math.hypot(p[0] - SPAWN_WORLD[0], p[1] - SPAWN_WORLD[1]), i) for i, p in enumerate(poses)]
            if near and min(near)[0] <= 1.5:
                self.index = min(near)[1]
        if self.index is not None and self.index < len(poses):
            self.rows.append((self.get_clock().now().nanoseconds / 1e9, *poses[self.index]))

    def drive(self, goal):
        message = NavigateToPose.Goal()
        message.pose.header.frame_id = "map"
        message.pose.pose.position.x, message.pose.pose.position.y = goal[0], goal[1]
        message.pose.pose.orientation.z, message.pose.pose.orientation.w = math.sin(goal[2] / 2), math.cos(goal[2] / 2)
        sent = self.nav.send_goal_async(message)
        rclpy.spin_until_future_complete(self, sent)
        result = sent.result().get_result_async()
        rclpy.spin_until_future_complete(self, result, timeout_sec=150)


def main():
    rclpy.init()
    probe = Probe()
    probe.nav.wait_for_server(15)
    end = time.time() + 3
    while time.time() < end:
        rclpy.spin_once(probe, timeout_sec=0.05)
    for goal in GOALS:
        probe.drive(goal)
    end = time.time() + 2
    while time.time() < end:
        rclpy.spin_once(probe, timeout_sec=0.05)
    json.dump({"truth": probe.rows}, open(sys.argv[1], "w"))
    print("DONE", len(probe.rows), "truth samples", flush=True)


if __name__ == "__main__":
    main()
