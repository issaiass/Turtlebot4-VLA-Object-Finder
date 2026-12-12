"""Does a marker correct a drifted pose? (plan 33-K.2 and 33-K.3, docs/tag_localization.md)

Runs in the application container. It moves the robot once (to the aisle A stop) and puts wrong poses into AMCL.
Usage: tag_probe.py OUT.json

At each stop (the dock, facing tag 0; then 2.5 m from tag 1) the robot stands still and, for each drift in DRIFTS:
  1. the tag localizer is stopped (SIGSTOP), a wrong pose is given to AMCL on /initialpose, and AMCL's error against
     the true pose is recorded for CONTROL_S: it stays, because a robot that does not move gives AMCL nothing to
     correct itself with. This is the control.
  2. the tag localizer is resumed (SIGCONT, also if this script fails) and the error is recorded until it is under
     0.10 m and for SETTLE_S after, with each correction the localizer reports. (This time includes the detections
     that queued while it was stopped, so it is longer than the delay of a running localizer.)
  3. the same drift is given again with the localizer running: the time to under the goal tolerance is the delay a
     robot really has.
The true pose is the Gazebo pose of the robot model (/ground_truth/poses), the same frame as the map.
"""
import json
import math
import os
import signal
import sys
import time

import rclpy
from geometry_msgs.msg import PoseWithCovarianceStamped
from nav2_msgs.action import NavigateToPose
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import String
from tf2_msgs.msg import TFMessage

DRIFTS = [(0.5, 0.3, 0.2), (-0.4, 0.2, -0.15), (0.0, -0.6, 0.3)]  # x (m), y (m), heading (rad) added to the true pose
GOAL_TOLERANCE_M = 0.25  # nav2.yaml xy_goal_tolerance
TOOK_EFFECT_M = 0.3  # the wrong pose is in AMCL when its error is above this
CONTROL_S = 5.0
SETTLE_S = 4.0
RESUME_LIMIT_S = 20.0
SPAWN_WORLD = (-3.0, -1.0)
SPAWN_TOLERANCE_M = 1.5
STOPS = [("dock, facing tag 0", None), ("aisle A stop, facing tag 1", (-6.0, -8.0, -math.pi / 2))]  # x, y, heading


def yaw_of(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def localizer_pids():
    me = os.getpid()
    found = []
    for entry in os.listdir("/proc"):
        if entry.isdigit() and int(entry) != me:
            try:
                command = open(f"/proc/{entry}/cmdline", "rb").read().replace(b"\0", b" ").decode()
            except OSError:
                continue
            if "tag_localizer" in command and "tag_probe" not in command and "ros2 launch" not in command:
                found.append(int(entry))
    return found


class Probe(Node):
    def __init__(self):
        super().__init__("tag_probe")
        self.amcl = self.truth = None
        self.truth_index = None
        self.corrections = []
        self.events = []  # (wall seconds, what, error in m): AMCL updates and the localizer's records
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        self.create_subscription(PoseWithCovarianceStamped, "/amcl_pose", self._amcl, qos_profile=latched)
        self.create_subscription(TFMessage, "/ground_truth/poses", self._truth, qos_profile=10)
        self.create_subscription(String, "/vlm_nav/tag_correction", self._correction, qos_profile=10)
        self.initial = self.create_publisher(PoseWithCovarianceStamped, "/initialpose", qos_profile=10)
        self.nav = ActionClient(self, NavigateToPose, "/navigate_to_pose")

    def _amcl(self, m):
        p = m.pose.pose
        self.amcl = (p.position.x, p.position.y, yaw_of(p.orientation))
        if self.truth is not None:
            self.events.append((time.time(), "amcl", self.error()[0]))

    def _correction(self, m):
        self.corrections.append(json.loads(m.data))
        self.events.append((time.time(), self.corrections[-1]["action"], None))

    def _truth(self, m):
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

    def error(self):
        return (math.hypot(self.amcl[0] - self.truth[0], self.amcl[1] - self.truth[1]),
                abs(wrap(self.amcl[2] - self.truth[2])))

    def give_pose(self, pose):
        message = PoseWithCovarianceStamped()
        message.header.frame_id = "map"
        message.pose.pose.position.x, message.pose.pose.position.y = pose[0], pose[1]
        message.pose.pose.orientation.z, message.pose.pose.orientation.w = math.sin(pose[2] / 2), math.cos(pose[2] / 2)
        message.pose.covariance[0] = message.pose.covariance[7] = 0.05**2
        message.pose.covariance[35] = 0.05**2
        self.initial.publish(message)

    def drive_to(self, goal):
        message = NavigateToPose.Goal()
        message.pose.header.frame_id = "map"
        message.pose.pose.position.x, message.pose.pose.position.y = goal[0], goal[1]
        heading = goal[2] if len(goal) > 2 else 0.0
        message.pose.pose.orientation.z, message.pose.pose.orientation.w = math.sin(heading / 2), math.cos(heading / 2)
        sent = self.nav.send_goal_async(message)
        rclpy.spin_until_future_complete(self, sent)
        result = sent.result().get_result_async()
        rclpy.spin_until_future_complete(self, result, timeout_sec=150)
        return result.done() and result.result().status == 4


def one_drift(probe, stop, drift):
    """The control, then the correction, for one drift. Returns the numbers."""
    pids = localizer_pids()
    if not pids:
        sys.exit("no tag_localizer process found")
    wrong = (probe.truth[0] + drift[0], probe.truth[1] + drift[1], wrap(probe.truth[2] + drift[2]))
    before = probe.error()
    rows, t0 = [], time.time()
    for pid in pids:
        os.kill(pid, signal.SIGSTOP)
    try:
        probe.corrections.clear()
        probe.give_pose(wrong)
        probe.spin_for(0.6)
        injected = probe.error()
        while time.time() - t0 < CONTROL_S:
            probe.spin_for(0.2)
            rows.append({"t": round(time.time() - t0, ndigits=2), "phase": "control", "error_m": probe.error()[0]})
        control_end = probe.error()
    finally:
        for pid in pids:
            os.kill(pid, signal.SIGCONT)
    resumed = time.time()
    under_tolerance = under_tenth = None
    while time.time() - resumed < RESUME_LIMIT_S:
        probe.spin_for(0.1)
        error = probe.error()
        elapsed = time.time() - resumed
        rows.append({"t": round(time.time() - t0, ndigits=2), "phase": "resumed", "error_m": error[0]})
        if under_tolerance is None and error[0] < GOAL_TOLERANCE_M:
            under_tolerance = elapsed
        if under_tenth is None and error[0] < 0.10:
            under_tenth = elapsed
        if under_tenth is not None and elapsed - under_tenth >= SETTLE_S:
            break
    # Settled. Now the same drift with the localizer running all along: the delay a robot really has.
    probe.spin_for(2.0)
    probe.corrections.clear()
    probe.events.clear()
    probe.give_pose(wrong)
    live_start, live_seconds, took_effect = time.time(), None, False
    while time.time() - live_start < RESUME_LIMIT_S and live_seconds is None:
        probe.spin_for(0.1)
        if probe.error()[0] > TOOK_EFFECT_M:
            took_effect = True  # the wrong pose is in; before this the old, right pose is still the latest
        elif took_effect and probe.error()[0] < GOAL_TOLERANCE_M:
            live_seconds = time.time() - live_start
    timeline = [(round(w - live_start, ndigits=2), kind, None if e is None else round(e, ndigits=3))
                for w, kind, e in probe.events]
    probe.spin_for(1.0)
    live_final = probe.error()
    final = probe.error()
    return {"stop": stop, "live_seconds_to_goal_tolerance": live_seconds, "live_final_m_rad": live_final,
            "live_corrections": list(probe.corrections), "live_timeline": timeline, "drift": list(drift),
            "error_before_m_rad": before, "error_injected_m_rad": injected,
            "control_end_m_rad": control_end, "seconds_to_goal_tolerance": under_tolerance,
            "seconds_to_under_0.10_m": under_tenth, "final_m_rad": final, "corrections": list(probe.corrections),
            "rows": rows}


def main():
    out = sys.argv[1]
    rclpy.init()
    probe = Probe()
    probe.nav.wait_for_server(15)
    probe.spin_for(3.0)
    if probe.amcl is None or probe.truth is None:
        sys.exit(f"missing input: amcl={probe.amcl} truth={probe.truth} (the robot must be at the dock at the start)")
    results = []
    try:
        for stop, goal in STOPS:
            if goal is not None and not probe.drive_to(goal):
                sys.exit(f"could not drive to {goal}")
            probe.spin_for(3.0)
            for drift in DRIFTS:
                results.append(one_drift(probe, stop, drift))
                r = results[-1]
                print(f"{stop} drift {drift}: injected {r['error_injected_m_rad'][0]:.2f} m, control end "
                      f"{r['control_end_m_rad'][0]:.2f} m, running localizer: goal tolerance after "
                      f"{r['live_seconds_to_goal_tolerance']} s, final {r['live_final_m_rad'][0]:.3f} m", flush=True)
                print("   timeline (s after the wrong pose):", r["live_timeline"][:8], flush=True)
                probe.spin_for(2.0)
    finally:
        if probe.amcl is not None:
            probe.drive_to(SPAWN_WORLD)  # leave the robot at the dock
        json.dump({"results": results}, open(out, "w"))
    print("DONE tag probe", flush=True)


if __name__ == "__main__":
    main()
