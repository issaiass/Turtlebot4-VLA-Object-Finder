"""Record AMCL, the EKF, wheel odometry and the true pose together while the robot drives (plan 33-F.2 and 33-F.3).

Runs in the application container. It moves the robot. Scoring is vlm_nav/fusion_compare.py.
Usage: fusion_probe.py OUT.json MODE X Y [X Y ...]
  MODE drive   drive to each goal in turn, then back to where the run started
  MODE freeze  the robot drives the first leg; after it has moved FREEZE_AFTER_M the goal is cancelled, AMCL is
               frozen with SIGSTOP, and the robot's own velocity is replayed open-loop for FREEZE_S (Nav2 cannot
               drive while AMCL is silent: its transform tolerance is 0.2 to 1 s and it aborts the goal). Then AMCL is
               resumed (SIGCONT, also if this script fails) and Nav2 drives the robot back. A lifecycle `deactivate`
               would make the Nav2 lifecycle manager restart the whole stack; FREEZE_S stays under its 4 s bond timeout.
Rows (10 a second): t, phase (drive | frozen | after), amcl, ekf, odom, truth: poses (x, y, yaw), plus the leg.
"""
import json
import math
import subprocess
import sys
import time

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped, Twist
from nav2_msgs.action import NavigateToPose
from nav_msgs.msg import Odometry
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from tf2_msgs.msg import TFMessage

FREEZE_AFTER_M = 1.5  # past the speed-up, so the freeze happens at the cruise speed
FREEZE_S = 3.5
LEG_TIMEOUT_S = 150
SPAWN_WORLD = (-3.0, -1.0)  # prepare the robot spawn: sim.launch.py `-x -3.0 -y -1.0`
SPAWN_TOLERANCE_M = 1.5  # the other moving models are more than 5 m from the dock
AMCL_PROCESS = ["pkill", "-{}", "-f", "nav2_amcl/amcl"]


def yaw_of(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def _twist(linear, angular):
    message = Twist()
    message.linear.x, message.angular.z = linear, angular
    return message


def pose_of(p):
    return (p.position.x, p.position.y, yaw_of(p.orientation))


class Probe(Node):
    def __init__(self):
        super().__init__("fusion_probe")
        self.amcl = self.ekf = self.odom = self.truth = None
        self.truth_index = None  # which entry of the pose list is the robot (the bridge drops the model names)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        self.create_subscription(PoseWithCovarianceStamped, "/amcl_pose", self._amcl, qos_profile=latched)
        self.create_subscription(Odometry, "/ekf/filtered", self._ekf, qos_profile=10)
        self.create_subscription(Odometry, "/odom", self._odom, qos_profile=qos_profile_sensor_data)
        self.create_subscription(TFMessage, "/ground_truth/poses", self._truth, qos_profile=10)
        self.nav = ActionClient(self, NavigateToPose, "/navigate_to_pose")
        self.cmd = self.create_publisher(Twist, "/cmd_vel", qos_profile=10)  # the base watchdog's input
        self.twist = (0.0, 0.0)

    def _amcl(self, m):
        self.amcl = pose_of(m.pose.pose)

    def _ekf(self, m):
        self.ekf = pose_of(m.pose.pose)

    def _odom(self, m):
        self.odom = pose_of(m.pose.pose)
        self.twist = (m.twist.twist.linear.x, m.twist.twist.angular.z)

    def _truth(self, m):
        """The robot is the entry nearest the spawn pose when the probe starts (the robot is at the dock then); that
        entry is followed by its position in the list. The list order is stable while the models stay the same."""
        poses = [(t.transform.translation.x, t.transform.translation.y, yaw_of(t.transform.rotation))
                 for t in m.transforms]
        if self.truth_index is None:
            near = [(math.hypot(p[0] - SPAWN_WORLD[0], p[1] - SPAWN_WORLD[1]), i) for i, p in enumerate(poses)]
            if near and min(near)[0] <= SPAWN_TOLERANCE_M:
                self.truth_index = min(near)[1]
        if self.truth_index is not None and self.truth_index < len(poses):
            self.truth = poses[self.truth_index]

    def spin_for(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            rclpy.spin_once(self, timeout_sec=0.02)

    def ready(self):
        return None not in (self.amcl, self.ekf, self.odom, self.truth)


def main():
    out, mode = sys.argv[1], sys.argv[2]
    numbers = [float(v) for v in sys.argv[3:]]
    rclpy.init()
    probe = Probe()
    probe.nav.wait_for_server(15)
    probe.spin_for(3.0)
    if not probe.ready():
        sys.exit(f"missing input: amcl={probe.amcl} ekf={probe.ekf} odom={probe.odom} truth={probe.truth} "
                 f"(the robot must be at the dock when the probe starts)")
    home = (probe.amcl[0], probe.amcl[1])
    goals = list(zip(numbers[0::2], numbers[1::2])) + [home]
    if mode == "freeze":
        goals = goals[:1] + [home]  # the first goal, interrupted by the freeze, then the way home
    rows, state = [], {"phase": "drive", "frozen_at": None, "start": probe.odom}
    t0 = time.time()

    def sample(leg):
        rows.append({"t": round(time.time() - t0, ndigits=2), "leg": leg, "phase": state["phase"],
                     "amcl": probe.amcl, "ekf": probe.ekf, "odom": probe.odom, "truth": probe.truth})

    try:
        for leg, goal in enumerate(goals):
            message = NavigateToPose.Goal()
            message.pose.header.frame_id = "map"
            message.pose.pose.position.x, message.pose.pose.position.y = float(goal[0]), float(goal[1])
            message.pose.pose.orientation.w = 1.0
            sent = probe.nav.send_goal_async(message)
            rclpy.spin_until_future_complete(probe, sent)
            handle = sent.result()
            result = handle.get_result_async()
            leg_start, last, frozen_now = time.time(), 0.0, False
            while not result.done() and time.time() - leg_start < LEG_TIMEOUT_S:
                rclpy.spin_once(probe, timeout_sec=0.02)
                if time.time() - last < 0.1:
                    continue
                last = time.time()
                if mode == "freeze" and leg == 0 and math.hypot(
                        probe.odom[0] - state["start"][0], probe.odom[1] - state["start"][1]) >= FREEZE_AFTER_M:
                    frozen_now = True
                    velocity = probe.twist  # the velocity at the moment of the freeze, before the cancel slows it
                    break
                sample(leg)
            if frozen_now:
                handle.cancel_goal_async()
                subprocess.run([a.format("STOP") for a in AMCL_PROCESS], check=True)
                state["phase"] = "frozen"
                end = time.time() + FREEZE_S
                while time.time() < end:
                    probe.cmd.publish(_twist(*velocity))
                    probe.spin_for(0.05)
                    sample(leg)
                probe.cmd.publish(Twist())
                subprocess.run([a.format("CONT") for a in AMCL_PROCESS], check=True)
                state["phase"] = "after"
                stop = time.time() + 2.0  # resting, AMCL catching up
                while time.time() < stop:
                    probe.spin_for(0.1)
                    sample(leg)
                continue  # the next goal is the way home
            probe.spin_for(1.0)
    finally:
        subprocess.run([a.format("CONT") for a in AMCL_PROCESS], check=False)  # never leave AMCL frozen
    json.dump({"mode": mode, "goals": goals, "rows": rows}, open(out, "w"))
    # The tracked entry must have moved like the odometry did, or it was not the robot.
    far = max(rows, key=lambda r: math.hypot(r["odom"][0] - rows[0]["odom"][0], r["odom"][1] - rows[0]["odom"][1]))
    moved_odom = math.hypot(far["odom"][0] - rows[0]["odom"][0], far["odom"][1] - rows[0]["odom"][1])
    moved_truth = math.hypot(far["truth"][0] - rows[0]["truth"][0], far["truth"][1] - rows[0]["truth"][1])
    print(f"farthest point: odometry moved {moved_odom:.2f} m, ground truth moved {moved_truth:.2f} m", flush=True)
    if abs(moved_odom - moved_truth) > 1.0:
        sys.exit("the ground-truth entry did not move like the odometry: it is not the robot")
    print("DONE", mode, len(rows), "rows", flush=True)


if __name__ == "__main__":
    main()
