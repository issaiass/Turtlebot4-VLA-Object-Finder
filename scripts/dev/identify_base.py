#!/usr/bin/env python3
"""Measure the simulated base: top speed, acceleration, stopping, and turning (plan task 32-I.1).

Runs inside the application container (needs rclpy and the running simulation). It publishes velocity steps to
/cmd_vel at 20 Hz (the base watchdog relays them), reads /odom and /scan, and prints one JSON document. A step is
skipped when the lidar shows less free floor than the step needs, and the run stops at once when something comes
closer than ABORT_M. It moves the robot: run it only in simulation, in an open area, with nothing else commanding.

    docker compose exec application bash -lc 'source /opt/ros/jazzy/setup.bash; python3 /tmp/identify_base.py'
"""
import json
import math
import sys
import time

import rclpy
from geometry_msgs.msg import Twist
from nav_msgs.msg import Odometry
from rclpy.node import Node
from sensor_msgs.msg import LaserScan

LINEAR = (0.1, 0.2, 0.25, 0.3, 0.4, 0.5, 0.8, 1.0)  # commanded m/s
ANGULAR = (0.3, 0.6, 1.0, 1.5, 2.0)  # commanded rad/s
PARTS = ()
PUSH_S = 3.0  # seconds (wall clock) of command per step; the analysis uses the simulation seconds it lasted
SETTLE_S = 2.5  # seconds of zero command watched after each step
RATE_HZ = 20.0
ABORT_M = 0.45  # stop the run if the lidar sees anything this close in the way
MARGIN_M = 0.6  # free floor needed beyond the distance a step would travel
BRAKE_MPS2 = 0.3  # the slowest braking seen (reverse); the room check allows for the stop


class Probe(Node):
    def __init__(self):
        super().__init__(node_name="identify_base")
        self.pub = self.create_publisher(Twist, "/cmd_vel", qos_profile=10)
        self.create_subscription(Odometry, "/odom", self.on_odom, qos_profile=10)
        self.create_subscription(LaserScan, "/scan", self.on_scan, qos_profile=qos_sensor())
        self.odom = []  # (t, x, y, yaw, vx, wz) from the message stamps
        self.scan = None

    def on_odom(self, msg):
        stamp = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9
        pose, twist = msg.pose.pose, msg.twist.twist
        yaw = 2.0 * math.atan2(pose.orientation.z, pose.orientation.w)
        self.odom.append((stamp, pose.position.x, pose.position.y, yaw, twist.linear.x, twist.angular.z))

    def on_scan(self, msg):
        self.scan = msg

    def sector_min(self, centre_rad, half_rad):
        """Nearest lidar return within half_rad of the direction centre_rad (0 is ahead); inf when none."""
        scan = self.scan
        if scan is None:
            return 0.0
        nearest = math.inf
        for index, distance in enumerate(scan.ranges):
            angle = math.remainder(scan.angle_min + index * scan.angle_increment - centre_rad, 2 * math.pi)
            if abs(angle) <= half_rad and scan.range_min < distance < scan.range_max:
                nearest = min(nearest, distance)
        return nearest

    def spin_for(self, seconds, linear, angular, watch):
        """Publish (linear, angular) for `seconds`, sampling at RATE_HZ; `watch` is the lidar direction to guard."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            nearest = self.sector_min(centre_rad=watch, half_rad=0.5)
            if nearest < ABORT_M:
                self.send(linear=0.0, angular=0.0)
                raise RuntimeError("abort: %.2f m toward %.1f rad (limit %.2f)" % (nearest, watch, ABORT_M))
            self.send(linear=linear, angular=angular)
            rclpy.spin_once(self, timeout_sec=1.0 / RATE_HZ)

    def send(self, linear, angular):
        msg = Twist()
        msg.linear.x = float(linear)
        msg.angular.z = float(angular)
        self.pub.publish(msg)


def qos_sensor():
    from rclpy.qos import qos_profile_sensor_data
    return qos_profile_sensor_data


def rnd(value, digits=3):
    return round(value, ndigits=digits)


def first_below(samples, limit):
    for t, value in samples:
        if value <= limit:
            return t
    return None


def trace(node, start_index, key):
    """The odom samples from start_index on as (t, value) pairs, value 4 for linear speed or 5 for angular."""
    first = node.odom[start_index][0]
    return [(row[0] - first, row[key]) for row in node.odom[start_index:]]


def first_reach(samples, target, after=0.0):
    for t, value in samples:
        if t >= after and abs(value) >= target:
            return t
    return None


SAMPLE_S = 0.1  # odometry arrives about every 0.05 to 0.1 s: faster than this cannot be told from instant


def analyse_step(samples, command, push, key_distance):
    """Figures for one step from (t, speed) samples. t counts from the start of the command.

    - steady: the mean speed over the last 0.8 s of the command;
    - reach90_s: time from the start to 90 percent of steady (a value within one sample means "instant");
    - accel: 0.9 * steady / reach90_s, or None when the speed was reached within SAMPLE_S (no acceleration limit seen);
    - stop_s and decel: the same for the fall to rest after the command went to zero.
    """
    window = [abs(v) for t, v in samples if push - 0.8 <= t <= push]
    steady = sum(window) / len(window) if window else 0.0
    out = {"command": command, "steady": rnd(steady, digits=4)}
    if steady < 0.02:
        out["note"] = "no motion"
        return out
    reach = first_reach(samples, 0.9 * steady)
    out["reach90_s"] = None if reach is None else rnd(reach, digits=3)
    out["accel"] = rnd(0.9 * steady / reach, digits=3) if reach is not None and reach > SAMPLE_S else None
    after = [(t - push, abs(v)) for t, v in samples if t >= push]
    quiet = first_below(after, 0.02 * (steady if steady > 0.05 else 0.05))
    out["stop_s"] = None if quiet is None else rnd(quiet, digits=3)
    out["decel"] = rnd(0.9 * steady / quiet, digits=3) if quiet is not None and quiet > SAMPLE_S else None
    out["travel"] = rnd(key_distance, digits=4)
    return out


def run(node):
    """The whole identification run; returns the results dict."""
    results = {"linear": [], "angular": [], "skipped": []}
    for _ in range(40):
        rclpy.spin_once(node, timeout_sec=0.1)
        if node.odom and node.scan is not None:
            break
    else:
        raise SystemExit("no odom or scan")
    try:
        steps(node, results, parts=PARTS)
    except RuntimeError as error:  # the guard stopped the run: keep what was measured
        results["aborted"] = str(error)
    node.send(linear=0.0, angular=0.0)
    return results


def steps(node, results, parts=("linear", "angular")):
    """The steps themselves; they add to `results` as they go."""
    for speed in LINEAR if "linear" in parts else ():
        for sign, watch, name in ((1.0, 0.0, "forward"), (-1.0, math.pi, "reverse")):
            need = speed * (PUSH_S + 0.5) + speed * speed / (2 * BRAKE_MPS2) + MARGIN_M
            free = node.sector_min(centre_rad=watch, half_rad=0.5)
            if free < need:
                skipped = {"step": f"{name} {speed}", "free_m": rnd(free, digits=2), "needed_m": rnd(need, digits=2)}
                results["skipped"].append(skipped)
                continue
            index = len(node.odom)
            x0, y0 = node.odom[-1][1], node.odom[-1][2]
            node.spin_for(seconds=0.3, linear=0.0, angular=0.0, watch=watch)
            index = len(node.odom)
            node.spin_for(seconds=PUSH_S, linear=sign * speed, angular=0.0, watch=watch)
            pushed = node.odom[-1][0] - node.odom[index][0]  # simulation seconds the command lasted
            node.spin_for(seconds=SETTLE_S, linear=0.0, angular=0.0, watch=watch)
            samples = trace(node, index, key=4)
            moved = math.dist((x0, y0), (node.odom[-1][1], node.odom[-1][2]))
            step = analyse_step(samples, command=sign * speed, push=pushed, key_distance=moved)
            step["push_sim_s"] = rnd(pushed, digits=2)
            step["direction"] = name
            results["linear"].append(step)
    for rate in ANGULAR if "angular" in parts else ():
        for sign, name in ((1.0, "left"), (-1.0, "right")):
            if node.sector_min(centre_rad=0.0, half_rad=math.pi) < 0.5:
                results["skipped"].append({"step": f"turn {name} {rate}", "free_m": "under 0.5"})
                continue
            node.spin_for(seconds=0.3, linear=0.0, angular=0.0, watch=0.0)
            index = len(node.odom)
            yaw0 = node.odom[-1][3]
            node.spin_for(seconds=2.0, linear=0.0, angular=sign * rate, watch=0.0)
            pushed = node.odom[-1][0] - node.odom[index][0]
            node.spin_for(seconds=SETTLE_S, linear=0.0, angular=0.0, watch=0.0)
            samples = trace(node, index, key=5)
            turned = abs(math.remainder(node.odom[-1][3] - yaw0, 2 * math.pi))
            step = analyse_step(samples, command=sign * rate, push=pushed, key_distance=turned)
            step["push_sim_s"] = rnd(pushed, digits=2)
            step["direction"] = name
            results["angular"].append(step)


def main():
    global PARTS
    PARTS = tuple(sys.argv[1:]) or ("linear", "angular")  # "linear", "angular", or both (the default)
    rclpy.init()
    node = Probe()
    try:
        results = run(node)
    finally:
        for _ in range(5):
            node.send(linear=0.0, angular=0.0)
            rclpy.spin_once(node, timeout_sec=0.05)
        node.destroy_node()
        rclpy.shutdown()
    json.dump(results, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
